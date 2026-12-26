# Features and user journeys

The same features are in the [web app](https://beta.nyiregyhazimetodista.hu) and in the iPhone, iPad and Mac app. Both use the public [API](https://github.com/church-helpers-hungary/bible-api/blob/main/docs/API_V2.md).
The screenshots are from the iPhone app in English, with BSB text.

## Journeys

### 1. "What does the Bible say about worry?"

<img src="images/1-question.png" width="260" alt="Search results for 'Do not worry about tomorrow'">

1. Type a question. It can be a whole sentence.
2. The line under the title says what was recognised, here a topic.
3. A known passage with that name comes first, then the results. Matching verses are highlighted inside their section.
4. "Related" lists cross-references. "+ more verses" widens the passage.
5. When a sermon is close enough to the question, a button opens up to three.

Behind it: [hybrid search](method/08-hybrid-search.md), [sermons](method/09-serving.md#sermons).

### 2. "Where is the Sermon on the Mount?"

<img src="images/2-named.png" width="260" alt="The Sermon on the Mount as a named passage">

The name finds the whole passage, Matthew 5–7. 339 passages are listed by their usual Hungarian and English names.

Behind it: [title vectors](method/03-vectorizing.md#what-gets-a-vector).

### 3. "How is Ruth related to David?"

<img src="images/3-graph.png" width="260" alt="Family path from Ruth to David"> <img src="images/4-family.png" width="260" alt="The twelve sons of Jacob">

The answer box comes from the graph: Ruth → Obed → Jesse → David. The same works for relatives ("sons of Jacob"), ancestors as a family tree ("Jézus ősei"), events at a place, and verses that name two people. Each name opens that person's page.

Not happy with the choice? Switch between **auto**, **text** and **graph** above the results. It does not search again.

Behind it: [graph search](method/07-knowledge-graph.md#answering-a-question-from-the-graph).

### 4. "Which James is this?"

<img src="images/6-names.png" width="260" alt="Four people called James">

Four people share the name. Each has a short description and a verse count. A tap opens family, tribe, events, places, dictionary articles and verses.

### 5. "What is the Greek word here?"

<img src="images/5-word.png" width="260" alt="Word study of agape">

1. Tap any underlined word in a verse, or search a Strong's number (`G26`).
2. The panel shows the original word, its meaning, how each translation renders it, dictionary articles, and its Greek or Hebrew counterpart.
3. The occurrences are sorted by similarity to the verse you came from.

Behind it: [word mapping](method/05-word-mapping.md).

### 6. Read a chapter

Open the reader, choose a book and chapter. Options: a second translation in parallel, the original text or meanings under each word, verses on separate lines. Words and names stay tappable.

### 7. Go straight to a verse

Type `John 3:16-18`, `Ján 3,16-18` or `Zsolt 23`. References skip the search by meaning.

### 8. Ask an AI assistant

Add `https://api.nyiregyhazimetodista.hu/v2/mcp` as a custom connector in Claude or another MCP client, then ask "Ki volt Ruth, és hogyan rokona Dávidnak?". The assistant uses ten tools over the same data, and each answer names its sources.

## Where each feature is

| Feature | Web | iPhone, iPad, Mac | MCP |
|---|---|---|---|
| Search by meaning and words, Hungarian and English | ✓ | ✓ | ✓ |
| References and Strong's numbers | ✓ | ✓ | ✓ |
| Named passages | ✓ | ✓ | ✓ |
| Graph answers, people and places | ✓ | ✓ | ✓ |
| Word study and occurrences | ✓ | ✓ | ✓ |
| Interlinear | ✓ | ✓ | ✓ |
| Cross-references | ✓ | ✓ | ✓ |
| Sermon recommendations | ✓ | ✓ | ✓ |
| Chapter reader | ✓ | ✓ | ✓ |
| Search history, kept on the device | ✓ | ✓ | – |
| Sample questions with expected verses | ✓ | ✓ | – |

Machine-made content is labelled: "gépi fordítás" for translated texts, "nem bibliai" for links from outside the Bible, and a question mark for uncertain relatives.
