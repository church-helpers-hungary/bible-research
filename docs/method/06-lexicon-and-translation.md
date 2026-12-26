# 6. Lexicon and Hungarian texts

The open lexicons and Bible dictionaries are in English. Two jobs made them usable in Hungarian.

## Short meanings

6,081 dictionary forms (`szeret`, not `szeretlek`) were written by Gemini from evidence: the word's lexicon entry and the words Hungarian Bibles really use for it. A checker rejects malformed answers and flags
suspicious ones. In a pilot of 300 words, a review found 3 clear errors. 1,494 names came straight from RK2011.

[`pipeline/glosses/`](../../pipeline/glosses/) holds the prompt, the runner and the checker.

## Long texts

54,458 texts (dictionary articles, definitions, descriptions, event titles) were translated by GPT-6.1 Sol through OpenAI's Batch API, for about $52.

| Tested | Outcome |
|---|---|
| Free models on Workers AI | all made meaning errors |
| Three large open models on a rented GPU | none fit to publish |
| Five commercial models, 44 texts | GPT-6.1 Sol and Gemini 3.8 Flash were clean and complete |

**Names were fixed first** and given to the translator as a glossary, so *Filippi* does not turn into an inflected form halfway through.

Code: [`pipeline/translate-api/`](../../pipeline/translate-api/), [`pipeline/translate-gpu/`](../../pipeline/translate-gpu/). Full comparison:
[RESEARCH_hungarian_descriptions_and_translation.md](../research/RESEARCH_hungarian_descriptions_and_translation.md).

**No person has proofread the bulk translation.** The apps label it "gépi fordítás" (machine translation) and link to the original.

Next: [knowledge graph](07-knowledge-graph.md)
