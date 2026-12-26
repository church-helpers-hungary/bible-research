import SwiftUI
import Observation

enum AppTab: Hashable { case search, reader, samples }

enum ReaderRoute: Hashable {
    case book(String)
    case chapter(String, Int, marks: String?)
}

/// What the side panel (inspector) shows. Words and names stack: the panel's own back button and
/// swipe go to the previous one.
enum PanelItem: Hashable {
    case word(strong: String, osis: String, pos: Int?)
    case entity(id: String, osis: String?)
    case settings, history, sermons
}

private let defaults = UserDefaults.standard
private func load<T: Codable>(_ key: String, _ fallback: T) -> T {
    defaults.data(forKey: key).flatMap { try? JSONDecoder().decode(T.self, from: $0) } ?? fallback
}
private func save<T: Codable>(_ key: String, _ value: T) {
    defaults.set(try? JSONEncoder().encode(value), forKey: key)
}

@MainActor @Observable
final class AppState {
    // reading settings, kept on this device
    var lang: String = load("lang", "hu") {
        didSet {
            save("lang", lang)
            // switching HU/EN re-runs the current search in the other language
            if oldValue != lang, results != nil { search(query) }
        }
    }
    var technical: Bool = load("technical", false) { didSet { save("technical", technical) } }
    var verseBreaks: Bool = load("verseBreaks", true) { didSet { save("verseBreaks", verseBreaks) } }
    var translationPref: [String: String] = load("translation", ["hu": "rk2011", "en": "bsb"]) { didSet { save("translation", translationPref) } }
    var glossLine: Bool = load("glossLine", false) { didSet { save("glossLine", glossLine) } }
    var origLine: Bool = load("origLine", false) { didSet { save("origLine", origLine) } }
    var parallel: String = load("parallel", "") { didSet { save("parallel", parallel) } }
    var fusion: Fusion = load("fusion", Fusion()) { didSet { save("fusion", fusion) } }
    var history: [HistoryItem] = load("history", []) { didSet { save("history", history) } }

    // the search
    var query = ""
    var results: SearchResponse?
    var loading = false
    var error: String?
    var names: NamesResponse?
    var searchMode = "auto" // auto | text | graph
    private var searchTask: Task<Void, Never>?
    private var namesTask: Task<Void, Never>?

    // navigation
    var tab: AppTab = .search
    var readerPath: [ReaderRoute] = []
    var panel: [PanelItem] = []
    var sermons: [Sermon] = []
    var served: Set<String>? // translations the API serves

    var hu: Bool { lang == "hu" }
    /// The translation searches run on (RK2011 / BSB).
    var searchTranslation: String { hu ? "rk2011" : "bsb" }
    /// The translation the reader picked for the current language.
    var tr: String { translationPref[lang] ?? searchTranslation }
    var interlinear: Bool { glossLine || origLine }
    func t(_ hu: String, _ en: String) -> String { self.hu ? hu : en }

    var readingTranslations: [Translation] { KNOWN.filter { served?.contains($0.id) ?? true } }

    // MARK: search

    func search(_ raw: String) {
        let q = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return }
        query = q
        results = nil // the previous results go away at once
        error = nil
        loading = true
        names = nil
        let (lang, fusion, tr) = (lang, fusion, searchTranslation)

        // names in the query (people, places) come from the graph next to the search; no graph, no card
        namesTask?.cancel()
        namesTask = Task {
            let n = try? await API.names(q, translation: tr)
            if !Task.isCancelled { names = n }
        }
        searchTask?.cancel()
        searchTask = Task {
            do {
                let r = try await API.search(q, lang: lang, fusion: fusion)
                guard !Task.isCancelled else { return }
                results = r
                // asked again: the old entry moves to the top instead of repeating
                history = [HistoryItem(date: .now, query: q, lang: lang)] + history.filter { !($0.query == q && $0.lang == lang) }.prefix(49)
            } catch {
                guard !Task.isCancelled else { return }
                self.error = error.localizedDescription
            }
            loading = false
        }
    }

    func clearSearch() {
        searchTask?.cancel()
        namesTask?.cancel()
        query = ""
        results = nil
        error = nil
        names = nil
        loading = false
    }

    // MARK: panel

    /// A word or name in the text: open it; the one already open closes.
    func open(_ item: PanelItem) {
        if panel.last == item { panel = []; return }
        hideKeyboard()
        // a list (settings, history, sermons) is replaced; words and names stack
        if let first = panel.first, [.settings, .history, .sermons].contains(first) { panel = [item] } else { panel.append(item) }
    }

    /// Settings, history or the sermons in the panel; the same list again closes it.
    func show(_ list: PanelItem) {
        panel = panel == [list] ? [] : [list]
        if !panel.isEmpty { hideKeyboard() }
    }

    /// A panel opening puts the keyboard away: otherwise it covers the panel (the search field keeps
    /// focus after a search, so "3 kapcsolódó prédikáció" opened under the keyboard).
    private func hideKeyboard() {
        #if os(iOS)
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        #endif
    }

    var selectedStrong: String? { if case .word(let s, _, _) = panel.last { s } else { nil } }
    var selectedEntity: String? { if case .entity(let id, _) = panel.last { id } else { nil } }

    /// Every tagged word and name in the text is a `bible://` link; this opens it.
    func handle(_ url: URL) -> OpenURLAction.Result {
        guard url.scheme == "bible", let c = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return .systemAction }
        let q = Dictionary(uniqueKeysWithValues: (c.queryItems ?? []).map { ($0.name, $0.value ?? "") })
        switch c.host {
        case "w": open(.word(strong: q["s"] ?? "", osis: q["at"] ?? "", pos: q["pos"].flatMap { Int($0) }))
        case "e": open(.entity(id: q["id"] ?? "", osis: q["at"].flatMap { $0.isEmpty ? nil : $0 }))
        case "read": openChapter(q["at"] ?? "")
        default: return .discarded
        }
        return .handled
    }

    /// The reader at a verse ("John.3.16"), or at a range's first verse with the range marked.
    func openChapter(_ osis: String, marks: String? = nil) {
        let p = osis.split(separator: ".").map(String.init)
        guard p.count >= 2, let ch = Int(p[1]) else { return }
        tab = .reader
        readerPath = [.book(p[0]), .chapter(p[0], ch, marks: marks ?? (p.count > 2 ? p[2] : nil))]
    }

    func loadServed() async {
        if served == nil { served = (try? await API.translations()).map(Set.init) }
    }
}

// MARK: links

func wordURL(_ w: Token, osis: String) -> URL? {
    var c = URLComponents()
    c.scheme = "bible"
    if let e = w.entity {
        c.host = "e"
        c.queryItems = [.init(name: "id", value: e), .init(name: "at", value: osis)]
    } else if let s = w.strong {
        c.host = "w"
        c.queryItems = [.init(name: "s", value: s), .init(name: "at", value: osis)] + (w.pos.map { [.init(name: "pos", value: String($0))] } ?? [])
    } else { return nil }
    return c.url
}

func entityURL(_ id: String) -> URL? {
    var c = URLComponents()
    c.scheme = "bible"
    c.host = "e"
    c.queryItems = [.init(name: "id", value: id)]
    return c.url
}

func readURL(_ osis: String) -> URL? {
    var c = URLComponents()
    c.scheme = "bible"
    c.host = "read"
    c.queryItems = [.init(name: "at", value: osis)]
    return c.url
}

/// Names as one line of links ("Salamon, Absolon, …"); each opens its person or place in the panel.
func nameLinks(_ refs: [EntityRef], hu: Bool, selected: String? = nil) -> AttributedString {
    var out = AttributedString()
    for (i, r) in refs.enumerated() {
        if i > 0 { out += AttributedString(", ") }
        let name = r.inferred == true ? (hu ? "névtelen" : "unnamed") : ((hu ? r.name_hu : nil) ?? r.name_en ?? r.name_hu ?? r.id)
        var a = AttributedString(name + (r.uncertain == true ? "?" : ""))
        a.link = entityURL(r.id)
        a.underlineStyle = Text.LineStyle(pattern: .dot, color: .cyan.opacity(0.6))
        if r.inferred == true { a.foregroundColor = .secondary; a.inlinePresentationIntent = .emphasized }
        if r.id == selected { a.inlinePresentationIntent = .stronglyEmphasized }
        out += a
        if let ref = r.ref {  // "Fülöp (Máté 14,3)", "Fülöp (Lukács 3,1)"
            let p = ref.split(separator: ".").map(String.init)
            let where_ = p.count == 3 ? "\(bookName(p[0], hu: hu)) \(p[1])\(hu ? "," : ":")\(p[2])" : ref
            var n = AttributedString(" (\(where_))"); n.foregroundColor = .secondary; out += n
        }
        if r.nonbiblical == true { var n = AttributedString(hu ? " (nem bibliai)" : " (not in the Bible)"); n.foregroundColor = .secondary; out += n }
    }
    return out
}

func copyToClipboard(_ s: String) {
    #if os(macOS)
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(s, forType: .string)
    #else
    UIPasteboard.general.string = s
    #endif
}
