# Biblia lexikon Beta v2 (Frontend)

Production web interface for `beta.nyiregyhazimetodista.hu` built with SvelteKit 2, TailwindCSS v4, and Lucide icons.

## Features

1. **Dual Language & Depth System:**
   - **Languages:** Hungarian (`HU`) and English (`EN`).
   - **Depths:**
     - **Minimal:** Focused, distraction-free search experience with ranked results.
     - **Technical:** Full transparency showing query routing reasons, model used (`bge-m3` vs `qwen3-8b`), latency breakdowns (Workers AI, Qdrant REST, D1, Worker CPU ms), weighted RRF scores, and pericope flooding cap stats.

2. **Multifaceted Verse Views:**
   - `Ékezetes (Accented)`: Natural reading text.
   - `Sima (Plain)`: Accentless search text (`text_plain`).
   - `Szavak (Words)`: Interactive word-by-word token view with Strong's tags and machine alignment confidence markers.
   - `Interlineáris (Interlinear)`: Original Greek/Hebrew text, lemma, transliteration, morphology tag, and English/Hungarian glosses.
   - `Párhuzamos (Parallel)`: Comparative side-by-side reading across translations.

3. **Slide-Over Word Study Panel:**
   - Desktop slide-over panel on the right / mobile swipe-back sub-page.
   - Lemma in original script (Greek/Hebrew) with transliteration and grammatical morphology.
   - English and Hungarian definitions (STEPBible TBESG/TBESH).
   - Frequency count and visual distribution bar chart across biblical books.
   - Semantically ranked parallel occurrences using sparse Strong's TF-IDF vectors, highlighting identical inflected forms.

4. **Public Evaluation System (`/eval`):**
   - 198 benchmark questions from `data/questions_reviewed.csv`.
   - Filters by language, category, and scope (`narrow`, `broad`, `parallel`).
   - One-click runner comparing live model retrievals against expected answers.
   - Interactive rating buttons (`Elsődleges`, `Kapcsolódó`, `Nem releváns`).
   - Live computation of metrics: `Recall@10`, `PrimaryHit@5`, `HitRate@5`, `MRR`, `GroupCoverage@10`.
   - One-click export to CSV, JSON, and Markdown evaluation reports.

5. **Private User Searches & Rating:**
   - Strict local device privacy: searches and feedback are stored only in client browser storage (`localStorage` / `IndexedDB`).
   - Optional feedback submission via Cloudflare Email Workers or mailto fallback.

## Development & Deployment

### Local Development
```bash
cd web
npm install
npm run dev
```

### Production Build (Cloudflare Pages)
```bash
npm run build
```
Generates a zero-latency static SPA in `web/build` ready to deploy to Cloudflare Pages:
```bash
npx wrangler pages deploy build --project-name bible-search-beta
```
