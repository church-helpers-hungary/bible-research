import Foundation

/// Thrown when the API cannot be reached or answers with an error. Nothing is ever made up in its place.
struct APIError: LocalizedError {
    var errorDescription: String?
}

@MainActor
enum API {
    /// Set in project.yml (APIBase): the live API, or the local one on the Mac.
    static let base = Bundle.main.object(forInfoDictionaryKey: "APIBase") as? String ?? "https://api.nyiregyhazimetodista.hu/v2"

    static func request<T: Decodable>(_ path: String, _ query: [String: String?] = [:], body: Encodable? = nil) async throws -> T {
        var c = URLComponents(string: base + path)!
        let items = query.compactMap { k, v in v.map { URLQueryItem(name: k, value: $0) } }
        if !items.isEmpty { c.queryItems = items }
        var req = URLRequest(url: c.url!)
        if let body {
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try JSONEncoder().encode(body)
        }
        let data: Data, res: URLResponse
        do { (data, res) = try await URLSession.shared.data(for: req) } catch {
            throw APIError(errorDescription: "A szolgáltatás nem érhető el. / The service is unreachable.")
        }
        if let http = res as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let detail = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["error"] as? String
            throw APIError(errorDescription: detail ?? "A szolgáltatás hibát jelzett (HTTP \(http.statusCode)).")
        }
        return try JSONDecoder().decode(T.self, from: data)
    }

    struct SearchBody: Encodable {
        struct F: Encodable { var verse_weight, window_weight, pericope_weight: Double }
        var q: String
        var lang: String
        var fusion: F
    }

    static func search(_ q: String, lang: String, fusion: Fusion) async throws -> SearchResponse {
        try await request("/search", body: SearchBody(q: q, lang: lang, fusion: .init(verse_weight: fusion.verse, window_weight: fusion.window, pericope_weight: fusion.pericope)))
    }

    static func names(_ q: String, translation: String) async throws -> NamesResponse {
        try await request("/names", ["q": q, "translation": translation])
    }

    static func word(_ strong: String, osis: String?, pos: Int?) async throws -> WordDetails {
        let o = osis?.isEmpty == false ? osis : nil
        return try await request("/words/\(strong.uppercased())", ["osis": o, "pos": o == nil ? nil : pos.map(String.init)])
    }

    static func occurrences(_ strong: String, from osis: String) async throws -> [WordOccurrence] {
        try await request("/words/\(strong)/occurrences", ["from": osis, "sort": "similarity"])
    }

    static func entity(_ id: String, translation: String, osis: String?, vfrom: Int = 0, vn: Int = 12) async throws -> EntityDetails {
        try await request("/entities/\(id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? id)",
                          ["translation": translation, "osis": osis, "vfrom": vfrom > 0 ? String(vfrom) : nil, "vn": vfrom > 0 ? String(vn) : nil])
    }

    static func context(_ osis: String, scope: String, translation: String) async throws -> ContextResponse {
        try await request("/verses/\(osis)/context", ["scope": scope, "translation": translation])
    }

    static func related(_ osis: [String], exclude: [String], translation: String) async throws -> [RelatedPassage] {
        struct R: Decodable { var items: [RelatedPassage] }
        let r: R = try await request("/related", ["osis": osis.joined(separator: ","), "exclude": exclude.joined(separator: ","), "translation": translation, "limit": "5"])
        return r.items
    }

    static func book(_ book: String, translation: String) async throws -> BookResponse {
        try await request("/read/\(book)", ["translation": translation])
    }

    static func translations() async throws -> [String] {
        struct T: Decodable { var id: String }
        let list: [T] = try await request("/translations")
        return list.map(\.id)
    }

    // Chapters and verse words are asked for again and again (expanding, interlinear): cached.
    private static var chapters: [String: Task<ChapterResponse, Error>] = [:]
    static func chapter(_ book: String, _ chapter: Int, translation: String) async throws -> ChapterResponse {
        let key = "\(translation)/\(book)/\(chapter)"
        let t = chapters[key] ?? Task { try await request("/read/\(book)/\(chapter)", ["translation": translation]) }
        chapters[key] = t
        do { return try await t.value } catch { chapters[key] = nil; throw error }
    }

    private static var words: [String: Task<VerseWords, Error>] = [:]
    static func verseWords(_ osis: String, translation: String) async throws -> [WordToken] {
        let key = "\(translation)/\(osis)"
        let t = words[key] ?? Task { try await request("/verses/\(osis)/words", ["translation": translation]) }
        words[key] = t
        do { return try await t.value.words ?? [] } catch { words[key] = nil; throw error }
    }

    /// Verse texts (osis -> text) of `par` for the given verses, one chapter request per chapter.
    static func parallelTexts(_ osisList: [String], par: String) async -> [String: String] {
        guard !par.isEmpty else { return [:] }
        var out: [String: String] = [:]
        let chapters = Set(osisList.map { $0.split(separator: ".").prefix(2).joined(separator: ".") })
        for bc in chapters {
            let p = bc.split(separator: ".").map(String.init)
            // not in that translation (a deuterocanonical chapter): no parallel line
            guard let ch = try? await chapter(p[0], Int(p[1]) ?? 1, translation: resolveParallel(par, book: p[0])) else { continue }
            for v in ch.verses { out[v.osis] = v.text }
        }
        return out
    }
}

// MARK: translations

struct Translation: Hashable, Identifiable {
    var id: String
    var label: String
    var lang: String
    var name: String
}

// reading translations, in menu order (the original-language texts are offered as 'orig' instead)
let KNOWN: [Translation] = [
    .init(id: "rk2011", label: "RK2011", lang: "hu", name: "Revideált Károli (2011)"),
    .init(id: "ruf", label: "RÚF", lang: "hu", name: "Revideált Új Fordítás (2014)"),
    .init(id: "uf", label: "ÚF", lang: "hu", name: "Újfordítású Biblia (1990)"),
    .init(id: "karoli1908", label: "Károli", lang: "hu", name: "Károli Gáspár (1908)"),
    .init(id: "knb", label: "KNB", lang: "hu", name: "Káldi-Neovulgata"),
    .init(id: "efo", label: "EFO", lang: "hu", name: "Egyszerű fordítás (2012)"),
    .init(id: "bsb", label: "BSB", lang: "en", name: "Berean Standard Bible"),
    .init(id: "kjv", label: "KJV", lang: "en", name: "King James Version"),
]

func labelOf(_ id: String) -> String {
    switch id {
    case "orig": "eredeti"
    case "sblgnt": "SBLGNT"
    case "wlc": "WLC"
    default: KNOWN.first { $0.id == id }?.label ?? id.uppercased()
    }
}

/// 'orig' means the Greek NT or the Hebrew OT, by book.
func resolveParallel(_ par: String, book: String) -> String {
    par == "orig" ? (BOOKS.first { $0.osis == book }?.testament == "NT" ? "sblgnt" : "wlc") : par
}

func bookName(_ osis: String, hu: Bool) -> String {
    BOOKS.first { $0.osis == osis }.map { hu ? $0.name_hu : $0.name_en } ?? osis
}
