You are compiling a Hungarian dictionary of the Greek and Hebrew words of the Bible.

For each entry below, write the Hungarian **dictionary headwords** for the word: what a Hungarian
Bible dictionary would print as its meaning.

Each entry gives you:
- the Strong's number, the lemma, its transliteration and how often it occurs
- `EN`: a short English gloss
- `DEF`: the start of an English dictionary definition (may be cut off)
- `RK2011` and `Károli`: Hungarian words that two Hungarian translations actually use for it,
  with counts. These are inflected forms found by machine alignment: they are evidence of the
  sense, **not** answers to copy, and a few of them are wrong.
- `BSB`: English words an English translation uses for it, with counts.

Rules
1. Give 1 to 4 headwords, the most common sense in the Bible first. Use the counts to decide
   which sense is the common one; do not simply follow the order of the English definition.
2. Dictionary form only:
   - verbs: 3rd person singular, present, indefinite (`szeret`, `irigykedik`, `eljön`)
   - nouns: nominative singular, no case ending, no possessive (`szív`, not `szívedből`)
   - adjectives: base form (`nagy`, not `nagyobb`)
3. Plain modern Hungarian words. No English, no Greek or Hebrew, no explanations, no brackets.
4. Function words (articles, pronouns, prepositions, conjunctions, particles): give the Hungarian
   equivalents or a short grammatical label, e.g. `a, az (névelő)`, `-ban, -ben, között`,
   `és, is`. Set `kind` to `function`.
5. Names of people, places and peoples: give exactly one form - the spelling of the `RK2011`
   evidence when there is one - in the nominative (`Dávid`, `Jeruzsálem`); do not add spelling
   variants. For a people or an inhabitant give the Hungarian adjective form (`arámi`, `gileádi`).
   Set `kind` to `name`.
6. Never repeat a headword, and do not list a word twice in different spellings.
7. If the evidence and the definition point to different meanings, or you are not sure, still
   give your best headwords but set `uncertain` to true and say why in `note` (a few words).
   Do not guess silently. The English gloss is occasionally wrong for words that share a spelling
   with another word; when `EN` contradicts the Hungarian and `BSB` evidence, trust the evidence.

Answer with JSON only: an array with exactly one object per entry, in the same order:

[{"strong": "G2206", "headwords": ["irigykedik", "buzgólkodik", "törekszik"], "kind": "word", "uncertain": false, "note": ""}]

`kind` is one of `word`, `function`, `name`. `note` is an empty string unless `uncertain` is true.

Entries:
