import Foundation

// The API's JSON, field names kept as the API sends them (snake_case), so no key mapping is needed.

struct Token: Codable, Hashable {
    var surface: String
    var strong: String?
    var pos: Int?
    var entity: String?
}

struct PassageVerse: Codable, Hashable, Identifiable {
    var osis: String
    var ref: String
    var verse_num: Int
    var text: String
    var text_plain: String?
    var is_hit: Bool?
    var gap_before: Bool?
    var words: [Token]?
    var title: String?
    var id: String { osis }
}

struct Passage: Codable, Identifiable {
    var rank: Int
    var view: String
    var title: String?
    var ref: String
    var translation: String
    var anchor_osis: String
    var total_verses: Int
    var truncated: Bool
    var score: Double
    var vector_cosine: Double?
    var ranks: [String: Int]?
    var match: String?
    var verses: [PassageVerse]
    var id: String { anchor_osis + view }
}

struct SearchDebug: Codable {
    var embed_time_ms: Double
    var qdrant_time_ms: Double
    var d1_time_ms: Double
    var cpu_time_ms: Double?
    var dimensions: Int
    var embedder: String?
    var retrieval_counts: [String: Int]?
    var fusion_weights: [String: Double]?
}

struct NamedPassage: Codable, Identifiable {
    struct Range: Codable, Hashable { var start: String; var end: String; var verses: Int; var ref: String }
    var id: String
    var name: String
    var ranges: [Range]
}

struct Sermon: Codable, Identifiable, Hashable {
    var sermon_id: String
    var author: String?
    var title: String?
    var date: String?
    var url: String?
    var lang: String?
    var bible_references: [String]
    var machine_translated: Bool
    var snippet: String
    var id: String { sermon_id }
}

struct SearchResponse: Codable {
    var query: String
    var route: String
    var route_reason: String
    var model: String
    var passages: [Passage]?
    var named_passages: [NamedPassage]?
    var sermon_recommendations: [Sermon]?
    var debug: SearchDebug?
}

// MARK: words

struct Rendering: Decodable, Hashable {
    var word: String
    var count: Int
    init(from decoder: Decoder) throws { // ["szeretet", 112]
        var c = try decoder.unkeyedContainer()
        word = try c.decode(String.self)
        count = try c.decode(Int.self)
    }
}

struct SourcedDescription: Codable, Hashable {
    var source: String
    var lang: String
    var title: String
    var text: String
    var note: String?
    var url: String?
    var text_hu: String?
    var title_hu: String?
}

struct WordDetails: Decodable {
    struct Here: Decodable {
        struct Parsing: Decodable { var code: String; var hu: String; var en: String }
        struct Tr: Decodable, Hashable { var id: String; var label: String; var text: String }
        var ref: String
        var surface: String
        var translit: String?
        var parsing: Parsing?
        var gloss: String?
        var translations: [Tr]
    }
    struct Equivalent: Decodable, Hashable {
        var strong: String
        var lemma: String
        var translit: String
        var gloss_hu: String?
        var gloss_en: String?
        var occurrences: Int
        var uncertain: Bool?
    }
    var strong: String
    var lemma: String
    var translit: String
    var gloss_en: String
    var gloss_hu: String?
    var is_machine_hu: Bool?
    var gloss_hu_source: String?
    var definition_en: String?
    var definition_hu: String?
    var descriptions: [SourcedDescription]?
    var here: Here?
    var renderings: [String: [Rendering]]?
    var equivalents: [Equivalent]?
    var total_occurrences: Int
    var total_verses: Int
    var distribution_by_book: [String: Int]
}

struct WordOccurrence: Decodable, Identifiable {
    var osis: String
    var ref: String
    var text: String
    var identical_form: Bool
    var similarity_score: Double?
    var id: String { osis }
}

struct WordToken: Decodable, Hashable {
    struct Orig: Decodable, Hashable { var surface: String; var translit: String? }
    var surface: String
    var strong: String?
    var token_pos: Int?
    var orig: Orig?
    var en: String?
    var entity: String?
}

struct VerseWords: Decodable { var words: [WordToken]? }

// MARK: graph

struct EntityRef: Codable, Hashable, Identifiable {
    var id: String
    var name_hu: String?
    var name_en: String?
    var kind: String?
    var gender: String?
    var brief: String?
    var brief_hu: String?
    var verse_count: Int?
    var start_year: Int?
    var generation: Int?
    var places: [EntityRef]?
    var inferred: Bool?
    var uncertain: Bool?
    var nonbiblical: Bool?
    var ref: String?  // first verse (OSIS), only when the list has another relative of the same name
}

struct EntityDetails: Decodable {
    struct V: Decodable, Hashable { var osis: String; var ref: String; var text: String; var is_here: Bool }
    struct W: Decodable, Hashable { var strong: String; var lemma: String }
    var id: String
    var kind: String
    var name_en: String
    var name_hu: String?
    var gender: String?
    var brief: String?
    var brief_hu: String?
    var article: String?
    var descriptions: [SourcedDescription]?
    var lat: Double?
    var lon: Double?
    var start_year: Int?
    var parents, children, siblings, partners, ancestors, groups, founders, founded, participants, places, members: [EntityRef]?
    var events, events_here, part_of, parts: [EntityRef]?
    var member_count: Int?
    var words: [W]?
    var verse_count: Int
    var verses: [V]
    var source_note: String?
}

struct NameMatch: Decodable, Hashable {
    var word: String
    var more: Int
    var candidates: [EntityRef]
}

struct GraphAnswer: Decodable, Hashable {
    struct Step: Decodable, Hashable {
        var entity: EntityRef
        var role: String?
        enum CodingKeys: String, CodingKey { case entity, role = "as" }
    }
    struct V: Decodable, Hashable { var osis: String; var ref: String; var text: String }
    var type: String // relation | pair
    var rel: String?
    var title: [String]?
    var subject: EntityRef?
    var items: [EntityRef]?
    var a: EntityRef?
    var b: EntityRef?
    var verse_count: Int?
    var verses: [V]?
    var path: [Step]?
}

struct NamesResponse: Decodable {
    struct Route: Decodable { var intent: String; var score: Double; var margin: Double }
    var names: [NameMatch]
    var suggestions: [EntityRef]?
    var answer: GraphAnswer?
    var graph_answer: GraphAnswer?
    var route: Route?
}

// MARK: reader

struct BookInfo: Codable, Hashable, Identifiable {
    var ord: Int
    var osis: String
    var name_hu: String
    var name_en: String
    var testament: String
    var id: String { osis }
}

struct ChapterResponse: Decodable {
    var book: BookInfo
    var chapter: Int
    var chapters: Int
    var verses: [PassageVerse]
}

struct BookResponse: Decodable {
    var book: BookInfo
    var chapters: Int
    var verse_counts: [Int]
}

struct ContextResponse: Decodable { var verses: [PassageVerse] }

struct RelatedPassage: Decodable, Identifiable {
    var osis: String
    var ref: String
    var votes: Int
    var section: String?
    var verses: [PassageVerse]
    var id: String { osis }
}

struct EvalQuestion: Decodable, Identifiable, Hashable {
    var id: String
    var lang: String
    var query: String
    var scope: String
    var expected_verses: [String]
    var primary_verses: [String]?
    var related_verses: [String]?
}

struct HistoryItem: Codable, Identifiable, Hashable {
    var id = UUID()
    var date: Date
    var query: String
    var lang: String
}

struct Fusion: Codable, Hashable {
    var verse = 0.5
    var window = 0.25
    var pericope = 0.25
}

func loadBundled<T: Decodable>(_ name: String) -> T {
    let url = Bundle.main.url(forResource: name, withExtension: "json")!
    return try! JSONDecoder().decode(T.self, from: Data(contentsOf: url))
}

let BOOKS: [BookInfo] = loadBundled("books")
let EVAL_QUESTIONS: [EvalQuestion] = loadBundled("eval_questions")
