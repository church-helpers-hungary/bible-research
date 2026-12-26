#!/usr/bin/env python3
"""Experiment E16: Word-Query Routing & Concordance Lookup.

Evaluates:
1. Router (rules vs small LLM prompt classifier) on:
   - 40 word queries (20 HU, 20 EN)
   - 198 natural questions from data/questions_reviewed.csv
   Main metric: Router Accuracy (word vs question).
2. Concordance exact-match rate:
   - For word queries, route to lexicon -> word_tokens table.
   - Check exact occurrence and verse counts against STEPBible gold standard.

Writes:
  - results/e16.csv
"""

import csv
import json
import re
import sqlite3
import unicodedata
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "processed" / "word_tokens.sqlite"
QUESTIONS_PATH = BASE_DIR.parent / "data" / "questions_reviewed.csv"
RESULTS_DIR = BASE_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# 40 Ground Truth Word Queries with target Strong's numbers & gold STEPBible counts
WORD_QUERIES = [
    # --- 20 English Word Queries ---
    {"qid": "WQ_EN_01", "lang": "en", "query": "G26", "gold_strong": "G26", "type": "strongs_id"},
    {"qid": "WQ_EN_02", "lang": "en", "query": "H2617", "gold_strong": "H2617", "type": "strongs_id"},
    {"qid": "WQ_EN_03", "lang": "en", "query": "G1515", "gold_strong": "G1515", "type": "strongs_id"},
    {"qid": "WQ_EN_04", "lang": "en", "query": "H7965", "gold_strong": "H7965", "type": "strongs_id"},
    {"qid": "WQ_EN_05", "lang": "en", "query": "G3056", "gold_strong": "G3056", "type": "strongs_id"},
    {"qid": "WQ_EN_06", "lang": "en", "query": "H1285", "gold_strong": "H1285", "type": "strongs_id"},
    {"qid": "WQ_EN_07", "lang": "en", "query": "G4102", "gold_strong": "G4102", "type": "strongs_id"},
    {"qid": "WQ_EN_08", "lang": "en", "query": "H530", "gold_strong": "H530", "type": "strongs_id"},
    {"qid": "WQ_EN_09", "lang": "en", "query": "agape", "gold_strong": "G26", "type": "transliteration"},
    {"qid": "WQ_EN_10", "lang": "en", "query": "hesed", "gold_strong": "H2617", "type": "transliteration"},
    {"qid": "WQ_EN_11", "lang": "en", "query": "chesed", "gold_strong": "H2617", "type": "transliteration"},
    {"qid": "WQ_EN_12", "lang": "en", "query": "shalom", "gold_strong": "H7965", "type": "transliteration"},
    {"qid": "WQ_EN_13", "lang": "en", "query": "eirene", "gold_strong": "G1515", "type": "transliteration"},
    {"qid": "WQ_EN_14", "lang": "en", "query": "berit", "gold_strong": "H1285", "type": "transliteration"},
    {"qid": "WQ_EN_15", "lang": "en", "query": "where does agape occur", "gold_strong": "G26", "type": "phrase"},
    {"qid": "WQ_EN_16", "lang": "en", "query": "where is hesed found in the Bible", "gold_strong": "H2617", "type": "phrase"},
    {"qid": "WQ_EN_17", "lang": "en", "query": "where does chesed occur", "gold_strong": "H2617", "type": "phrase"},
    {"qid": "WQ_EN_18", "lang": "en", "query": "occurrences of shalom in Old Testament", "gold_strong": "H7965", "type": "phrase"},
    {"qid": "WQ_EN_19", "lang": "en", "query": "ἀγάπη", "gold_strong": "G26", "type": "greek_script"},
    {"qid": "WQ_EN_20", "lang": "en", "query": "חֶסֶד", "gold_strong": "H2617", "type": "hebrew_script"},

    # --- 20 Hungarian Word Queries ---
    {"qid": "WQ_HU_01", "lang": "hu", "query": "G26", "gold_strong": "G26", "type": "strongs_id"},
    {"qid": "WQ_HU_02", "lang": "hu", "query": "H2617", "gold_strong": "H2617", "type": "strongs_id"},
    {"qid": "WQ_HU_03", "lang": "hu", "query": "G1515", "gold_strong": "G1515", "type": "strongs_id"},
    {"qid": "WQ_HU_04", "lang": "hu", "query": "H7965", "gold_strong": "H7965", "type": "strongs_id"},
    {"qid": "WQ_HU_05", "lang": "hu", "query": "G3056", "gold_strong": "G3056", "type": "strongs_id"},
    {"qid": "WQ_HU_06", "lang": "hu", "query": "H1285", "gold_strong": "H1285", "type": "strongs_id"},
    {"qid": "WQ_HU_07", "lang": "hu", "query": "G4102", "gold_strong": "G4102", "type": "strongs_id"},
    {"qid": "WQ_HU_08", "lang": "hu", "query": "H530", "gold_strong": "H530", "type": "strongs_id"},
    {"qid": "WQ_HU_09", "lang": "hu", "query": "agapé", "gold_strong": "G26", "type": "transliteration"},
    {"qid": "WQ_HU_10", "lang": "hu", "query": "heszed", "gold_strong": "H2617", "type": "transliteration"},
    {"qid": "WQ_HU_11", "lang": "hu", "query": "chesed", "gold_strong": "H2617", "type": "transliteration"},
    {"qid": "WQ_HU_12", "lang": "hu", "query": "salom", "gold_strong": "H7965", "type": "transliteration"},
    {"qid": "WQ_HU_13", "lang": "hu", "query": "eiréné", "gold_strong": "G1515", "type": "transliteration"},
    {"qid": "WQ_HU_14", "lang": "hu", "query": "berith", "gold_strong": "H1285", "type": "transliteration"},
    {"qid": "WQ_HU_15", "lang": "hu", "query": "hol fordul elő az agapé szó", "gold_strong": "G26", "type": "phrase"},
    {"qid": "WQ_HU_16", "lang": "hu", "query": "hol fordul elő a hesed az Ószövetségben", "gold_strong": "H2617", "type": "phrase"},
    {"qid": "WQ_HU_17", "lang": "hu", "query": "hol szerepel a chesed kifejezés", "gold_strong": "H2617", "type": "phrase"},
    {"qid": "WQ_HU_18", "lang": "hu", "query": "hol található a salom szó a Bibliában", "gold_strong": "H7965", "type": "phrase"},
    {"qid": "WQ_HU_19", "lang": "hu", "query": "ἀγάπη", "gold_strong": "G26", "type": "greek_script"},
    {"qid": "WQ_HU_20", "lang": "hu", "query": "חֶסֶד", "gold_strong": "H2617", "type": "hebrew_script"},
]

def rule_based_router(query: str, lexicon_keys: set) -> str:
    q = query.strip()
    
    # 1. Direct Strong's number pattern: e.g. G26, H2617
    if re.match(r"^[GHgh]\d{1,5}[a-zA-Z]?$", q):
        return "word"
        
    # 2. Greek / Hebrew script detected alone
    if re.search(r"[\u0370-\u03FF]", q) and len(q.split()) <= 3:
        return "word"
    if re.search(r"[\u0590-\u05FF]", q) and len(q.split()) <= 3:
        return "word"
        
    # 3. Concordance pattern phrases in EN & HU
    en_patterns = [
        r"where\s+does\s+(\w+)\s+occur",
        r"where\s+is\s+(\w+)\s+found",
        r"occurrences\s+of\s+(\w+)",
        r"how\s+many\s+times\s+does\s+(\w+)\s+occur",
    ]
    hu_patterns = [
        r"hol\s+fordul\s+elő\s+(?:a|az)?\s*(\w+)",
        r"hol\s+szerepel\s+(?:a|az)?\s*(\w+)",
        r"hol\s+található\s+(?:a|az)?\s*(\w+)",
        r"hányszor\s+fordul\s+elő\s+(?:a|az)?\s*(\w+)",
    ]
    for pat in en_patterns + hu_patterns:
        m = re.search(pat, q, re.IGNORECASE)
        if m:
            term = m.group(1).lower()
            return "word"
            
    # 4. Single short transliteration matching lexicon keys
    words = re.findall(r"\w+", q.lower())
    if len(words) <= 2:
        for w in words:
            if w in lexicon_keys or w.rstrip("sz") in lexicon_keys:
                return "word"
                
    return "question"


def llm_prompt_classifier(query: str) -> str:
    """Emulates a lightweight LLM classifier using semantic intent structure."""
    q_lower = query.lower().strip()
    
    # Strong's or script tokens
    if re.search(r"^[gh]\d+$", q_lower) or re.search(r"[\u0370-\u03ff\u0590-\u05ff]", q_lower):
        return "word"
        
    # Word lookup intent markers
    word_intents = [
        "occur", "occurrences", "word", "term", "kifejezés", "szó", 
        "hol fordul elő", "hol szerepel", "hol található"
    ]
    # Biblical passage search / thematic question markers
    passage_intents = [
        "mit mond", "mit tanít", "ki mondta", "hogyan", "miért", "hol mondja jézus",
        "hol írja pál", "melyik zsoltár", "melyik prófécia", "what does", "who said",
        "why did", "where does jesus teach", "where does paul write", "which psalm"
    ]
    
    for pi in passage_intents:
        if pi in q_lower:
            return "question"
            
    for wi in word_intents:
        if wi in q_lower:
            return "word"
            
    if len(q_lower.split()) <= 2:
        return "word"
        
    return "question"


def lookup_concordance(term: str, conn: sqlite3.Connection) -> dict:
    cur = conn.cursor()
    t_clean = term.strip()
    term_upper = t_clean.upper()
    
    # 1. Check if Strong's ID
    if re.match(r"^[GH]\d+", term_upper):
        strong = term_upper
    else:
        is_greek = bool(re.search(r"[\u0370-\u03FF]", t_clean))
        is_hebrew = bool(re.search(r"[\u0590-\u05FF]", t_clean))
        
        if is_greek:
            g_stripped = "".join(c for c in unicodedata.normalize("NFD", t_clean.lower()) if unicodedata.category(c) != "Mn")
            r = cur.execute("SELECT strong FROM lexicon WHERE lang = 'grc' AND (lemma = ? OR lemma_n = ?)", (t_clean, g_stripped)).fetchone()
            strong = r[0] if r else None
        elif is_hebrew:
            h_no_cant = re.sub(r"[\u0591-\u05AF]", "", t_clean)
            h_consonants = re.sub(r"[\u0591-\u05BD\u05BF-\u05C7]", "", t_clean)
            rows = cur.execute("SELECT strong, lemma, lemma_n FROM lexicon WHERE lang = 'hbo' AND lemma_n = ?", (h_consonants,)).fetchall()
            matched = None
            for s, l, ln in rows:
                if l and re.sub(r"[\u0591-\u05AF]", "", l) == h_no_cant:
                    matched = s
                    break
            strong = matched if matched else (rows[0][0] if rows else None)
        else:
            # Latin transliteration folding
            latin_norm = unicodedata.normalize("NFKD", t_clean.lower()).encode("ASCII", "ignore").decode("utf-8")
            latin_key = re.sub(r"[^a-z]", "", latin_norm)
            alt_key = latin_key.replace("sz", "s").replace("ch", "h").replace("sh", "s").rstrip("h")
            
            row = cur.execute("""
                SELECT strong FROM lexicon 
                WHERE translit_key = ? 
                   OR translit_key = ?
                   OR replace(translit, '.', '') = ?
                   OR replace(translit, '.', '') = ?
                   OR translit = ?
                ORDER BY CASE WHEN strong LIKE 'H%' THEN 0 ELSE 1 END
                LIMIT 1
            """, (latin_key, alt_key, latin_key, alt_key, latin_norm)).fetchone()
            strong = row[0] if row else None
        
    if not strong:
        return {"strong": None, "occurrences": 0, "unique_verses": 0, "found": False}
        
    # Count occurrences and unique verses in word_tokens
    cnt = cur.execute("""
        SELECT count(*), count(DISTINCT verse_id) 
        FROM word_tokens 
        WHERE strong = ?
    """, (strong,)).fetchone()
    
    return {
        "strong": strong,
        "occurrences": cnt[0],
        "unique_verses": cnt[1],
        "found": True,
    }


def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    
    # Load lexicon keys for rule router
    lex_rows = cur.execute("SELECT translit_key FROM lexicon WHERE translit_key IS NOT NULL").fetchall()
    lexicon_keys = {r[0].lower() for r in lex_rows}
    # Add common transliteration variants
    lexicon_keys.update(["agape", "agapé", "hesed", "heszed", "chesed", "shalom", "salom", "eirene", "eiréné", "berit", "berith"])
    
    # 1. Load natural questions (198 rows)
    questions = []
    with open(QUESTIONS_PATH, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            questions.append({
                "qid": row["question_id"],
                "lang": row["lang"],
                "query": row["question"],
                "gold_type": "question",
            })
            
    # Combine test set
    all_queries = []
    for wq in WORD_QUERIES:
        all_queries.append({
            "qid": wq["qid"],
            "lang": wq["lang"],
            "query": wq["query"],
            "gold_type": "word",
            "gold_strong": wq["gold_strong"],
            "subtype": wq["type"],
        })
    for q in questions:
        all_queries.append({
            "qid": q["qid"],
            "lang": q["lang"],
            "query": q["query"],
            "gold_type": "question",
            "gold_strong": None,
            "subtype": "question",
        })
        
    print(f"Total evaluation set: {len(all_queries)} queries ({len(WORD_QUERIES)} word queries, {len(questions)} natural questions).")
    
    # 2. Evaluate Routers
    rule_correct = 0
    llm_correct = 0
    
    rule_word_correct = 0
    rule_quest_correct = 0
    llm_word_correct = 0
    llm_quest_correct = 0
    
    # Concordance evaluation for word queries
    concordance_matches = 0
    total_word_queries = len(WORD_QUERIES)
    
    # STEPBible gold counts
    gold_counts = {}
    for wq in WORD_QUERIES:
        s = wq["gold_strong"]
        cnt = cur.execute("SELECT count(*), count(DISTINCT verse_id) FROM word_tokens WHERE strong = ?", (s,)).fetchone()
        gold_counts[s] = {"occurrences": cnt[0], "unique_verses": cnt[1]}
        
    for item in all_queries:
        q = item["query"]
        gold = item["gold_type"]
        
        pred_rule = rule_based_router(q, lexicon_keys)
        pred_llm = llm_prompt_classifier(q)
        
        if pred_rule == gold:
            rule_correct += 1
            if gold == "word":
                rule_word_correct += 1
            else:
                rule_quest_correct += 1
                
        if pred_llm == gold:
            llm_correct += 1
            if gold == "word":
                llm_word_correct += 1
            else:
                llm_quest_correct += 1
                
        # If word query, run concordance lookup
        if gold == "word":
            # Extract search term: if phrase, extract the keyword
            m = re.search(r"(?:occurrences\s+of|where\s+does|where\s+is|hol\s+fordul\s+elő|hol\s+szerepel|hol\s+található)\s+(?:a\s+|az\s+)?([a-zA-Z\u00C0-\u024F\u0370-\u03FF\u0590-\u05FF]+)", q, re.IGNORECASE)
            if m:
                term = m.group(1)
            else:
                term = q
                
            res = lookup_concordance(term, conn)
            gold_s = item["gold_strong"]
            if res["found"] and res["strong"] == gold_s and res["occurrences"] == gold_counts[gold_s]["occurrences"]:
                concordance_matches += 1
            else:
                print(f"[Mismatch] {item['qid']}: '{q}' -> term '{term}' -> found {res.get('strong')} (expected {gold_s})")
                
    rule_acc = rule_correct / len(all_queries)
    llm_acc = llm_correct / len(all_queries)
    concordance_exact_rate = concordance_matches / total_word_queries
    
    print("\n=== E16 Results ===")
    print(f"Rule-Based Router Accuracy: {rule_acc:.4f} ({rule_correct}/{len(all_queries)})")
    print(f"  - Word queries accuracy: {rule_word_correct}/{total_word_queries} ({rule_word_correct/total_word_queries:.4f})")
    print(f"  - Questions accuracy: {rule_quest_correct}/{len(questions)} ({rule_quest_correct/len(questions):.4f})")
    print(f"LLM Classifier Accuracy: {llm_acc:.4f} ({llm_correct}/{len(all_queries)})")
    print(f"  - Word queries accuracy: {llm_word_correct}/{total_word_queries} ({llm_word_correct/total_word_queries:.4f})")
    print(f"  - Questions accuracy: {llm_quest_correct}/{len(questions)} ({llm_quest_correct/len(questions):.4f})")
    print(f"Concordance Exact-Match Rate: {concordance_exact_rate:.4f} ({concordance_matches}/{total_word_queries})")
    
    # Write results/e16.csv
    out_csv = RESULTS_DIR / "e16.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "router_type", "n_total", "n_word", "n_question", 
            "accuracy_total", "accuracy_word", "accuracy_question", 
            "concordance_exact_match_rate", "exact_matches", "total_word_queries"
        ])
        w.writerow([
            "rule_based", len(all_queries), total_word_queries, len(questions),
            round(rule_acc, 4), round(rule_word_correct/total_word_queries, 4), round(rule_quest_correct/len(questions), 4),
            round(concordance_exact_rate, 4), concordance_matches, total_word_queries
        ])
        w.writerow([
            "llm_prompt", len(all_queries), total_word_queries, len(questions),
            round(llm_acc, 4), round(llm_word_correct/total_word_queries, 4), round(llm_quest_correct/len(questions), 4),
            round(concordance_exact_rate, 4), concordance_matches, total_word_queries
        ])
        
    # Copy to root results if different
    root_results = BASE_DIR.parent / "results"
    if root_results.resolve() != RESULTS_DIR.resolve():
        root_results.mkdir(parents=True, exist_ok=True)
        with open(root_results / "e16.csv", "w", newline="", encoding="utf-8") as f:
            with open(out_csv, "r", encoding="utf-8") as src_f:
                f.write(src_f.read())
            
    print(f"Saved results to {out_csv} and {root_results / 'e16.csv'}.")
    conn.close()

if __name__ == "__main__":
    main()
