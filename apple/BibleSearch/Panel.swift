import SwiftUI
import MapKit

/// The inspector's content: a navigation stack of what was opened in it. The first item is the
/// root; every word or name opened from inside is pushed, so Back and the edge swipe step back.
struct PanelHost: View {
    @Environment(AppState.self) private var state

    var body: some View {
        if let first = state.panel.first {
            NavigationStack(path: Binding(get: { Array(state.panel.dropFirst()) }, set: { state.panel = [first] + $0 })) {
                PanelView(item: first)
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button(role: .close) { state.panel = [] }.keyboardShortcut(.cancelAction)
                        }
                    }
                    .navigationDestination(for: PanelItem.self) { PanelView(item: $0) }
            }
            .environment(\.openURL, OpenURLAction { state.handle($0) })
        }
    }
}

struct PanelView: View {
    @Environment(AppState.self) private var state
    var item: PanelItem

    var body: some View {
        Group {
            switch item {
            case .word(let s, let osis, let pos): WordStudy(strong: s, osis: osis, pos: pos)
            case .entity(let id, let osis): EntityStudy(id: id, osis: osis)
            case .settings: SettingsForm()
            case .history: HistoryList()
            case .sermons: SermonList()
            }
        }
        .formStyle(.grouped)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
    }
}

// MARK: word

private struct WordStudy: View {
    @Environment(AppState.self) private var state
    var strong: String
    var osis: String
    var pos: Int?
    @State private var word: WordDetails?
    @State private var occurrences: [WordOccurrence]?
    @State private var error: String?

    var body: some View {
        Form {
            if let error { Text(error).foregroundStyle(.red) }
            if let w = word { content(w) } else if error == nil { ProgressView().frame(maxWidth: .infinity) }
        }
        .navigationTitle(word?.lemma ?? strong)
        .task(id: "\(strong)|\(osis)|\(pos ?? -1)") {
            do {
                word = try await API.word(strong, osis: osis, pos: pos)
                do { occurrences = try await API.occurrences(strong, from: osis) } catch { occurrences = []; self.error = error.localizedDescription }
            } catch { self.error = error.localizedDescription }
        }
    }

    @ViewBuilder private func content(_ w: WordDetails) -> some View {
        let hu = state.hu
        let rtl = w.strong.hasPrefix("H")
        Section {
            VStack(alignment: .leading, spacing: 6) {
                Text(w.lemma).font(.largeTitle).fontDesign(.serif)
                Text("\(Text(w.translit).italic()) \(Text(w.strong).font(.caption.monospaced()).foregroundStyle(.tertiary))").foregroundStyle(.secondary)
                if hu, let g = w.gloss_hu {
                    Text(g).font(.title3).fontDesign(.serif).padding(.top, 6)
                    Text(w.gloss_en).font(.subheadline).foregroundStyle(.secondary)
                    if w.is_machine_hu == true {
                        Text(w.gloss_hu_source == "aligned" ? "így fordítja az RK2011 (gépi illesztés)" : w.gloss_hu_source == "name" ? "névalak az RK2011-ből (gépi illesztés)" : "gépi fordítás")
                            .font(.caption2).foregroundStyle(.secondary)
                    }
                } else {
                    Text(w.gloss_en).font(.title3).fontDesign(.serif).padding(.top, 6)
                }
            }
        }

        // the original word at the place that was clicked
        if let here = w.here {
            Section(state.t("Az eredeti szöveg itt", "The original here") + " · " + here.ref) {
                Text("\(Text(here.surface).font(.title2).fontDesign(.serif)) \(Text(here.translit ?? "").italic().foregroundStyle(.secondary))")
                    .environment(\.layoutDirection, rtl ? .rightToLeft : .leftToRight)
                if let p = here.parsing, !p.hu.isEmpty {
                    Text("\(hu ? p.hu : p.en) \(Text(p.code).font(.caption2.monospaced()).foregroundStyle(.tertiary))").font(.subheadline)
                }
                if let g = here.gloss {
                    Text("\(state.t("szó szerint (angolul):", "literally:")) \(Text(g).italic())").font(.subheadline).foregroundStyle(.secondary)
                }
                ForEach(here.translations, id: \.self) { t in
                    LabeledContent(t.label) { Text(t.text).fontDesign(.serif) }
                }
            }
        }

        // how the translations render it everywhere
        if let r = w.renderings, !(r["rk2011"] ?? []).isEmpty || !(r["bsb"] ?? []).isEmpty {
            Section(state.t("Így fordítják a Bibliában", "How it is rendered across the Bible")) {
                ForEach([("rk2011", "RK2011"), ("bsb", "BSB")], id: \.0) { id, label in
                    if let list = r[id], !list.isEmpty {
                        LabeledContent(label) {
                            Text(list.map { "\($0.word) \($0.count)" }.joined(separator: " · ")).multilineTextAlignment(.leading)
                        }
                    }
                }
            }
        }

        // the other Testament, joined through the Septuagint
        if let eqs = w.equivalents, !eqs.isEmpty {
            let greek = w.strong.hasPrefix("G")
            Section {
                ForEach(eqs, id: \.self) { eq in
                    NavigationLink(value: PanelItem.word(strong: eq.strong, osis: "", pos: nil)) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(eq.lemma).font(.title3).fontDesign(.serif)
                            Text(eq.translit).font(.caption).italic().foregroundStyle(.secondary)
                            Text((hu ? eq.gloss_hu : nil) ?? eq.gloss_en ?? "").lineLimit(1)
                            Spacer()
                            if eq.uncertain == true { Text("?").foregroundStyle(.secondary).help(state.t("bizonytalan párosítás", "uncertain match")) }
                            Text("\(eq.occurrences)×").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                        }
                    }
                }
            } header: {
                Text(greek ? state.t("Ószövetségi megfelelők", "Old Testament equivalents") : state.t("Újszövetségi megfelelők", "New Testament equivalents"))
            } footer: {
                Text((greek ? state.t("Ezeket a héber szavakat fordítja ez a görög szó a Septuagintában", "Hebrew words this Greek word translates in the Septuagint") : state.t("Ezekkel a görög szavakkal fordítja a Septuaginta", "Greek words the Septuagint translates it with")) + " · Abbott-Smith")
            }
        }

        // how often, where
        Section {
            Expandable(open: false) {
                let books = w.distribution_by_book.sorted { (order[$0.key] ?? 99) < (order[$1.key] ?? 99) }
                let top = Double(books.map(\.value).max() ?? 1)
                ForEach(books, id: \.key) { b, n in
                    LabeledContent {
                        Text("\(n)").monospacedDigit()
                    } label: {
                        HStack {
                            Text(bookName(b, hu: hu)).frame(width: 90, alignment: .leading).lineLimit(1)
                            ProgressView(value: Double(n), total: top).tint(.orange)
                        }
                    }
                    .font(.caption)
                }
            } label: {
                Text("\(w.total_occurrences)× · \(w.total_verses) \(state.t("versben", "verses"))")
            }
            if let def = w.definition_en, !def.isEmpty {
                Expandable(open: def.count < 320) {
                    Text((hu ? w.definition_hu.flatMap { $0.isEmpty ? nil : $0 } : nil) ?? def).font(.callout).foregroundStyle(.primary.opacity(0.85))
                } label: {
                    LabeledContent(hu ? (w.definition_hu?.isEmpty == false ? "Szótári szócikk (gépi fordítás)" : "Szótári szócikk (angol)") : "Dictionary entry",
                                   value: w.strong.hasPrefix("H") ? "BDB" : "Abbott-Smith")
                }
            }
        }

        if let d = w.descriptions, !d.isEmpty { DescriptionSections(items: d) }

        // where else
        Section {
            if let occ = occurrences {
                if occ.isEmpty { Text(state.t("Nincs más előfordulás.", "No other occurrence.")).foregroundStyle(.secondary) }
                ForEach(occ) { o in
                    Button { state.openChapter(o.osis) } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            HStack {
                                Text(o.ref).font(.caption.weight(.semibold))
                                Spacer()
                                if o.identical_form { Text("=").foregroundStyle(.green).help(state.t("azonos alak", "identical form")) }
                                Text("\(Int(((o.similarity_score ?? 0) * 100).rounded()))%").monospacedDigit().foregroundStyle(.secondary)
                            }
                            .font(.caption)
                            Text(o.text).font(.subheadline).fontDesign(.serif).foregroundStyle(.secondary)
                        }
                    }
                    .buttonStyle(.plain)
                }
            } else {
                ProgressView()
            }
        } header: {
            Text(state.t("Hasonló előfordulások", "Similar occurrences"))
        } footer: {
            Text(hu ? "Csak ez az egy szó (\(w.strong)) számít: azok a versek, ahol előfordul. A sorrendet a vers teljes szókincsének hasonlósága adja a megnyitott verséhez (TF-IDF koszinusz), nem a szó maga."
                    : "Only this one word (\(w.strong)) counts: the verses where it occurs. Order is the similarity of each verse's whole vocabulary to the verse you opened (TF-IDF cosine), not the word itself.")
        }
    }

    private var order: [String: Int] { Dictionary(uniqueKeysWithValues: BOOKS.map { ($0.osis, $0.ord) }) }
}

// MARK: descriptions

/// Texts about a person, place or word, one section per source with its licence. Hungarian sources
/// first and open; a machine translation shows with the original one tap away.
private struct DescriptionSections: View {
    @Environment(AppState.self) private var state
    var items: [SourcedDescription]
    var only: [String]? = nil
    var except: [String]? = nil
    @State private var original: Set<String> = []

    private static let label: [String: (String, String, String)] = [
        "wikipedia_hu": ("Wikipédia (magyar)", "Wikipedia (Hungarian)", "CC BY-SA 4.0"),
        "wikipedia_en": ("Wikipédia (angol)", "Wikipedia (English)", "CC BY-SA 4.0"),
        "passage": ("A bibliai szövegben (RÚF)", "In the Bible text (Hungarian, RÚF)", "szakaszcímek · első versek"),
        "easton": ("Easton bibliai szótára (1897, angol)", "Easton's Bible Dictionary (1897)", "közkincs · public domain"),
        "smith": ("Smith bibliai szótára (1863, angol)", "Smith's Bible Dictionary (1863)", "közkincs · public domain"),
        "isbe": ("ISBE bibliai enciklopédia (1915, angol)", "International Standard Bible Encyclopedia (1915)", "közkincs · public domain"),
        "hitchcock": ("A név jelentése (Hitchcock, 1869, angol)", "Meaning of the name (Hitchcock's Bible Names, 1869)", "közkincs · public domain"),
        "bdb": ("Brown–Driver–Briggs héber szótár (1906, angol)", "Brown-Driver-Briggs Hebrew lexicon (1906)", "közkincs · Open Scriptures CC BY 4.0"),
        "tipnr": ("Leírás (angol, gépi)", "Description (AI-written)", "STEPBible · CC BY 4.0"),
    ]
    private static let orderHU = ["wikipedia_hu", "passage", "hitchcock", "easton", "smith", "isbe", "bdb", "wikipedia_en", "tipnr"]
    private static let orderEN = ["hitchcock", "easton", "smith", "isbe", "bdb", "wikipedia_en", "tipnr", "wikipedia_hu", "passage"]

    var body: some View {
        let hu = state.hu
        let order = hu ? Self.orderHU : Self.orderEN
        let shown = items.filter { (only?.contains($0.source) ?? true) && !(except?.contains($0.source) ?? false) }
        let groups = Dictionary(grouping: shown, by: \.source).sorted { (order.firstIndex(of: $0.key) ?? 99) < (order.firstIndex(of: $1.key) ?? 99) }
        ForEach(Array(groups.enumerated()), id: \.element.key) { gi, g in
            let l = Self.label[g.key] ?? (g.key, g.key, "")
            Section {
                Expandable(open: gi == 0 && (g.value.first?.lang == "hu") == hu) {
                    ForEach(Array(g.value.enumerated()), id: \.offset) { i, d in
                        let key = "\(g.key)\(i)"
                        VStack(alignment: .leading, spacing: 6) {
                            if g.value.count > 1 { Text((hu ? d.title_hu : nil) ?? d.title).font(.subheadline.weight(.medium)) }
                            Text(hu && d.text_hu != nil && !original.contains(key) ? d.text_hu! : d.text).font(.callout).foregroundStyle(.primary.opacity(0.85))
                            if hu && d.text_hu != nil {
                                Button(original.contains(key) ? "magyar fordítás" : "eredeti angol szöveg") {
                                    if original.contains(key) { original.remove(key) } else { original.insert(key) }
                                }
                                .font(.footnote).buttonStyle(.borderless)
                            }
                            if let u = d.url.flatMap(URL.init(string:)) {
                                Link(state.t("Teljes szócikk a Wikipédián ↗", "Full article on Wikipedia ↗"), destination: u).font(.caption2)
                            }
                        }
                    }
                } label: {
                    let label = hu && g.value.first?.text_hu != nil ? l.0.replacingOccurrences(of: ", angol)", with: ", gépi fordítás)").replacingOccurrences(of: "(angol, gépi)", with: "(gépi, fordítva)") : (hu ? l.0 : l.1)
                    VStack(alignment: .leading) {
                        Text(label).font(.subheadline)
                        Text(l.2).font(.caption2).foregroundStyle(.secondary)
                    }
                }
            }
        }
    }
}

/// A fold-out row that can start open (used instead of DisclosureGroup everywhere in the panel).
private struct Expandable<Content: View, Label: View>: View {
    @State var open: Bool
    @ViewBuilder var content: Content
    @ViewBuilder var label: Label
    // Not DisclosureGroup: in a Form it indents its content, which wasted a fifth of a phone's width.
    var body: some View {
        Button { withAnimation(.snappy) { open.toggle() } } label: {
            HStack {
                label
                Spacer(minLength: 8)
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.secondary)
                    .rotationEffect(.degrees(open ? 90 : 0))
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        if open { content }
    }
}

// MARK: entity

private struct EntityStudy: View {
    @Environment(AppState.self) private var state
    var id: String
    var osis: String?
    @State private var e: EntityDetails?
    @State private var extra: [EntityDetails.V] = []
    @State private var noMore = false
    @State private var loadingMore = false
    @State private var error: String?

    var body: some View {
        Form {
            if let error { Text(error).foregroundStyle(.red) }
            if let e { content(e) } else if error == nil { ProgressView().frame(maxWidth: .infinity) }
        }
        .navigationTitle(e.map { (state.hu ? $0.name_hu : nil) ?? $0.name_en } ?? "")
        .tint(.primary)
        .task(id: id + state.tr) {
            do { e = try await API.entity(id, translation: state.tr, osis: osis); extra = []; noMore = false } catch { self.error = error.localizedDescription }
        }
    }

    @ViewBuilder private func content(_ e: EntityDetails) -> some View {
        let hu = state.hu
        let lead = hu ? ["wikipedia_hu", "passage"] : ["wikipedia_en"]
        let kinds: [String: (String, String)] = ["person": ("személy", "person"), "place": ("hely", "place"), "group": ("csoport", "group"), "event": ("esemény", "event"), "being": ("természetfeletti lény", "supernatural being"), "other": ("egyéb név", "other name")]
        Section {
            VStack(alignment: .leading, spacing: 4) {
                Text(((kinds[e.kind].map { hu ? $0.0 : $0.1 } ?? e.kind) + (e.gender == "Male" ? state.t(" · férfi", " · man") : e.gender == "Female" ? state.t(" · nő", " · woman") : "")).uppercased())
                    .font(.caption2).foregroundStyle(.secondary)
                Text((hu ? e.name_hu : nil) ?? e.name_en).font(.largeTitle).fontDesign(.serif)
                if hu, let h = e.name_hu, h != e.name_en { Text(e.name_en).font(.subheadline).foregroundStyle(.secondary) }
            }
            // someone the Bible does not name ("father of Elizabeth") has no word of their own
            if let words = e.words, !words.isEmpty, e.name_en.first?.isLowercase == false {
                ForEach(words, id: \.self) { w in
                    NavigationLink(value: PanelItem.word(strong: w.strong, osis: osis ?? e.verses.first?.osis ?? "", pos: nil)) {
                        Text("\(Text(w.lemma).fontDesign(.serif)) \(Text(w.strong).font(.caption2.monospaced()).foregroundStyle(.secondary))")
                    }
                }
            }
            if let b = e.brief {
                Text(hu ? e.brief_hu ?? b + " (angol)" : b).font(.subheadline)
            }
        }

        if let d = e.descriptions, !d.isEmpty { DescriptionSections(items: d, only: lead) }

        if let lat = e.lat, let lon = e.lon {
            Section {
                let c = CLLocationCoordinate2D(latitude: lat, longitude: lon)
                Map(initialPosition: .region(MKCoordinateRegion(center: c, latitudinalMeters: 60_000, longitudinalMeters: 60_000))) {
                    Marker((hu ? e.name_hu : nil) ?? e.name_en, coordinate: c)
                }
                .frame(height: 200)
                .listRowInsets(EdgeInsets())
            }
        }

        if e.kind == "event", let y = e.start_year {
            Text("\(year(y)) \(Text(state.t("(hagyományos kronológia)", "(traditional chronology)")).font(.caption).foregroundStyle(.secondary))")
        }

        let family: [(String, [EntityRef]?)] = [
            (state.t("Szülők", "Parents"), e.parents), (state.t("Házastárs", "Spouse"), e.partners), (state.t("Testvérek", "Siblings"), e.siblings),
            (state.t("Gyermekek", "Children"), e.children), (state.t("Ős", "Ancestor"), e.ancestors), (state.t("Törzs, nép", "Tribe, people"), e.groups),
            (state.t("Alapította", "Founded by"), e.founders), (state.t("Alapított", "Founded"), e.founded), (state.t("Résztvevők", "Participants"), e.participants),
            (state.t("Helyszín", "Place"), e.places),
        ].filter { !($0.1 ?? []).isEmpty }
        if !family.isEmpty {
            Section {
                ForEach(family, id: \.0) { label, items in
                    // one line when it fits ("Törzs, nép · Edóm"); else the label above and the names
                    // below from the left, not a ragged right-aligned block
                    ViewThatFits(in: .horizontal) {
                        LabeledContent(label) { Text(nameLinks(items ?? [], hu: hu)).lineLimit(1).fixedSize() }
                        VStack(alignment: .leading, spacing: 3) {
                            Text(label).font(.subheadline).foregroundStyle(.secondary)
                            Text(nameLinks(items ?? [], hu: hu)).frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }
            }
        }

        if e.kind == "group", let n = e.member_count, n > 0 {
            Section("\(state.t("Tagjai", "Members")) · \(n)") {
                Text(nameLinks(e.members ?? [], hu: hu) + AttributedString(n > (e.members?.count ?? 0) ? " …" : ""))
            }
        }

        let events: [(String, [EntityRef]?)] = [
            (state.t("Események", "Events"), e.events), (state.t("Itt történt", "Happened here"), e.events_here),
            (state.t("Része ennek", "Part of"), e.part_of), (state.t("Részei", "Parts"), e.parts),
        ].filter { !($0.1 ?? []).isEmpty }
        ForEach(events, id: \.0) { label, items in
            Section(label) {
                ForEach(items ?? []) { ev in
                    LabeledContent {
                        Text(year(ev.start_year)).monospacedDigit()
                    } label: {
                        Text(nameLinks([ev], hu: hu) + ((ev.places ?? []).isEmpty ? AttributedString() : AttributedString(" · ") + nameLinks(ev.places ?? [], hu: hu)))
                    }
                }
            }
        }

        if let d = e.descriptions, !d.isEmpty {
            DescriptionSections(items: d, except: lead)
        } else if let a = e.article {
            Section {
                Expandable(open: false) { Text(a).font(.callout).foregroundStyle(.primary.opacity(0.85)) } label: { Text(state.t("Leírás (angol)", "Description")) }
            }
        }

        // groups such as "Júda törzse" are named in no verse of their own
        if e.verse_count > 0 {
            let all = e.verses + extra
            Section("\(e.verse_count) \(state.t("versben", "verses"))") {
                ForEach(passages(all), id: \.first!.osis) { p in
                    Button { state.openChapter(p[0].osis) } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(p.count == 1 ? p[0].ref : "\(p[0].ref)–\(p.last!.osis.split(separator: ".").last ?? "")")
                                .font(.caption.weight(.semibold)).foregroundStyle(p.contains { $0.is_here } ? .orange : .primary)
                            Text(p.map { (p.count > 1 ? "\($0.osis.split(separator: ".").last ?? "") " : "") + $0.text }.joined(separator: " "))
                                .font(.subheadline).fontDesign(.serif).foregroundStyle(.secondary)
                        }
                    }
                    .buttonStyle(.plain)
                }
                if all.count < e.verse_count && !noMore {
                    Button(loadingMore ? "…" : (hu ? "+ további versek (még \(e.verse_count - all.count))" : "+ more verses (\(e.verse_count - all.count) left)")) {
                        Task { await more(e, have: all) }
                    }
                    .disabled(loadingMore)
                }
            }
        }

        if let s = e.source_note { Section { Text("\(state.t("Forrás", "Source")): \(s)").font(.caption2).foregroundStyle(.secondary) } }
    }

    // neighbouring verses of one chapter are one passage
    private func passages(_ vs: [EntityDetails.V]) -> [[EntityDetails.V]] {
        func ch(_ o: String) -> String { o.split(separator: ".").prefix(2).joined(separator: ".") }
        func n(_ o: String) -> Int { Int(o.split(separator: ".").last ?? "") ?? 0 }
        return vs.reduce(into: [[EntityDetails.V]]()) { acc, v in
            if let prev = acc.last?.last, ch(prev.osis) == ch(v.osis), n(v.osis) == n(prev.osis) + 1 { acc[acc.count - 1].append(v) } else { acc.append([v]) }
        }
    }

    private func more(_ e: EntityDetails, have: [EntityDetails.V]) async {
        loadingMore = true
        defer { loadingMore = false }
        do {
            let next = try await API.entity(e.id, translation: state.tr, osis: osis, vfrom: have.count, vn: 30)
            let seen = Set(have.map(\.osis))
            let fresh = next.verses.filter { !seen.contains($0.osis) }
            if fresh.isEmpty { noMore = true } else { extra += fresh }
        } catch { self.error = error.localizedDescription }
    }

    private func year(_ y: Int?) -> String {
        guard let y else { return "" }
        return y < 0 ? state.t("Kr. e. \(-y)", "\(-y) BC") : state.t("Kr. u. \(y)", "AD \(y)")
    }
}

// MARK: settings, history, sermons

private struct SettingsForm: View {
    @Environment(AppState.self) private var state

    var body: some View {
        @Bindable var state = state
        let mine = state.readingTranslations.filter { $0.lang == state.lang }
        Form {
            Section {
                Picker(state.t("Nyelv", "Language"), selection: $state.lang) {
                    Text("Magyar").tag("hu")
                    Text("English").tag("en")
                }
                Picker(state.t("Fordítás", "Translation"), selection: Binding(get: { state.tr }, set: {
                    state.translationPref[state.lang] = $0
                    if state.parallel == $0 { state.parallel = "" }
                })) {
                    ForEach(mine) { Text("\($0.label) · \($0.name)").tag($0.id) }
                }
            } footer: {
                Text(state.t("A keresésre és az olvasóra is érvényes, ezen az eszközön tárolva.", "For search and the reader; kept on this device."))
            }
            Section(state.t("A szavak alatt", "Under each word")) {
                Toggle(state.t("angol jelentés", "English meaning"), isOn: $state.glossLine)
                Toggle(state.t("eredeti szó (görög / héber)", "original word (Greek / Hebrew)"), isOn: $state.origLine)
            }
            Section(state.t("Párhuzamos szöveg a vers alatt", "Parallel text under each verse")) {
                Picker(state.t("Párhuzamos", "Parallel"), selection: $state.parallel) {
                    Text(state.t("nincs", "none")).tag("")
                    Text(state.t("eredeti (görög / héber)", "original (Greek / Hebrew)")).tag("orig")
                    ForEach(state.readingTranslations.filter { $0.id != state.tr }) { Text("\($0.label) · \($0.name)").tag($0.id) }
                }
            }
            Section(state.t("Megjelenés", "Display")) {
                Toggle(state.t("versenként új sor", "one verse per line"), isOn: $state.verseBreaks)
                Toggle(state.t("részletek (mért adatok, súlyok)", "details (measured numbers, weights)"), isOn: $state.technical)
            }
            if state.technical {
                Section(state.t("Fúziós súlyok", "Fusion weights")) {
                    LabeledContent(state.t("vers", "verse") + String(format: " %.2f", state.fusion.verse)) { Slider(value: $state.fusion.verse, in: 0...1, step: 0.05) }
                    LabeledContent(state.t("ablak", "window") + String(format: " %.2f", state.fusion.window)) { Slider(value: $state.fusion.window, in: 0...1, step: 0.05) }
                    LabeledContent(state.t("szakasz", "section") + String(format: " %.2f", state.fusion.pericope)) { Slider(value: $state.fusion.pericope, in: 0...1, step: 0.05) }
                }
            }
        }
        .navigationTitle(state.t("Beállítások", "Settings"))
    }
}

private struct HistoryList: View {
    @Environment(AppState.self) private var state
    @State private var confirmClear = false

    var body: some View {
        let groups = Dictionary(grouping: state.history) { Calendar.current.startOfDay(for: $0.date) }.sorted { $0.key > $1.key }
        List {
            if state.history.isEmpty {
                ContentUnavailableView(state.t("Még nincs keresés.", "No searches yet."), systemImage: "clock")
            }
            ForEach(groups, id: \.key) { day, items in
                Section(dayLabel(day)) {
                    ForEach(items) { item in
                        Button {
                            state.panel = []
                            state.tab = .search
                            if item.lang != state.lang { state.lang = item.lang }
                            state.search(item.query)
                        } label: {
                            HStack(alignment: .firstTextBaseline) {
                                Text(item.date, format: .dateTime.hour().minute()).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                                Text(item.query).fontDesign(.serif).lineLimit(1)
                                Spacer()
                                if item.lang != state.lang { Text(item.lang.uppercased()).font(.caption2).foregroundStyle(.secondary) }
                            }
                        }
                        .buttonStyle(.plain)
                    }
                    .onDelete { idx in
                        let gone = Set(idx.map { items[$0].id })
                        state.history.removeAll { gone.contains($0.id) }
                    }
                }
            }
        }
        .navigationTitle(state.t("Előzmények", "History"))
        .toolbar {
            if !state.history.isEmpty {
                ToolbarItemGroup(placement: .primaryAction) {
                    ShareLink(item: historyJSON, preview: SharePreview("bible_search_history.json"))
                    Button(state.t("mind törlése", "clear all"), systemImage: "trash", role: .destructive) { confirmClear = true }
                }
            }
        }
        .confirmationDialog(state.t("Törlöd az összes előzményt erről az eszközről?", "Delete all history from this device?"), isPresented: $confirmClear) {
            Button(state.t("mind törlése", "clear all"), role: .destructive) { state.history = [] }
        }
    }

    private var historyJSON: String {
        let enc = JSONEncoder()
        enc.outputFormatting = .prettyPrinted
        enc.dateEncodingStrategy = .iso8601
        return String(decoding: (try? enc.encode(state.history)) ?? Data(), as: UTF8.self)
    }

    private func dayLabel(_ d: Date) -> String {
        if Calendar.current.isDateInToday(d) { return state.t("Ma", "Today") }
        if Calendar.current.isDateInYesterday(d) { return state.t("Tegnap", "Yesterday") }
        return d.formatted(.dateTime.year().month(.wide).day().locale(Locale(identifier: state.hu ? "hu_HU" : "en_GB")))
    }
}

private struct SermonList: View {
    @Environment(AppState.self) private var state
    @State private var open: Set<String> = []

    var body: some View {
        List {
            Section {
                ForEach(state.sermons) { s in
                    VStack(alignment: .leading, spacing: 4) {
                        if let u = s.url.flatMap(URL.init(string:)) {
                            // opens Safari: the arrow says it leaves the app
                            Link(destination: u) {
                                Text("\(s.title ?? "—") \(Image(systemName: "arrow.up.right.square"))")
                            }
                            .font(.headline).fontDesign(.serif)
                            .accessibilityHint(state.t("Külső oldal, a böngészőben nyílik meg", "External site, opens in the browser"))
                        } else {
                            Text(s.title ?? "—").font(.headline).fontDesign(.serif)
                        }
                        Text(([s.author, s.date.map { String($0.prefix(4)) }, s.bible_references.isEmpty ? nil : s.bible_references.joined(separator: "; "),
                               s.machine_translated ? state.t("gépi fordítás", "machine translation") : nil, s.lang == "en" && state.hu ? "angol" : nil]
                            .compactMap { $0 }).joined(separator: " · "))
                            .font(.caption).foregroundStyle(.secondary)
                        Text(s.snippet).font(.subheadline).fontDesign(.serif).foregroundStyle(.secondary)
                            .lineLimit(open.contains(s.id) ? nil : 4)
                            .onTapGesture { if open.contains(s.id) { open.remove(s.id) } else { open.insert(s.id) } }
                    }
                }
            } footer: {
                Text(state.t("A kérdéshez legjobban illő prédikációk.", "The sermons closest to the question."))
            }
        }
        .navigationTitle(state.t("Kapcsolódó prédikációk", "Related sermons"))
    }
}
