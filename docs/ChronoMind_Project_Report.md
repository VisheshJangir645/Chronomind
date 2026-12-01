> **Implementation Status Note:** The current production codebase ([README.md](../README.md)) operates as a deterministic multi-source historical corroboration engine (`Wikipedia`, `Wikidata`, `Library of Congress`, `OpenAlex`) and schema-agnostic `DatasetIngestor` on FastAPI, paired with a TanStack Start + Cloudflare Workers Studio UI (`custom frontend/app/`). The ML/graph components described below (`FLAN-T5`, `SentenceTransformers`, `FAISS`, `Neo4j`) are optional or aspirational; see [metrics/REPORT.md](../metrics/REPORT.md) for measured runtime metrics.

# AI Project 
## INT428 (ARTIFICIAL INTELLIGENCE ESSENTIALS)
## COMPUTER SCIENCE AND ENGINEERING

**Submitted by:**  
Registration Number: [Insert Registration Number]  
Roll No.: [Insert Roll Number]  
Section: [Insert Section]  

**Submitted to:**  
[Insert Faculty Name]  

**Student Name:** Vishesh Jangir  
**Branch & Semester:** B. Tech CSE / [Insert Semester]  
**Project Title:** ChronoMind — AI-Powered Historical Timeline Generator  
**Guide/Faculty Name:** [Insert Faculty Name]  

---

## Student Declaration
To whom so ever it may concern

I hereby declare that the project work entitled "ChronoMind — AI-Powered Historical Timeline Generator" is an authentic record of my own work carried out as requirements of AI Project for the award of B. Tech degree in Computer Science and Engineering from Lovely Professional University, Phagwara. All the information furnished in this AI project report is based on my own intensive work and is genuine.

**Name of the student:** Vishesh Jangir  
**Registration Number:** [Insert Registration Number]  
**Dated:** 4th May 2026  

---

## ACKNOWLEDGEMENT
I express my sincere gratitude to my project mentor for providing invaluable guidance, continuous support, and motivation throughout the development of this project. Their insightful suggestions and expert advice have been instrumental in shaping this work.

I extend my heartfelt thanks to the School of Computer Science and Engineering, Lovely Professional University, for providing the necessary infrastructure and resources that facilitated the successful completion of this project.

I am also grateful to my fellow students and peers who provided constructive feedback and encouragement throughout the development process. Finally, I would like to thank my family for their unwavering support and encouragement.

---

## TABLE OF CONTENTS
1. Front page
2. Declaration
3. Acknowledgement
4. Table of Contents
5. **Section A:** Project Overview
6. **Section B:** Model & API Details
7. **Section C:** Context & Data Handling
8. **Section D:** Model Configuration & Behavior
9. **Section E:** Technology Stack
10. **Section F:** Implementation Evidence (Code Snippets & Description)
11. **Section G:** GitHub Repository Link
12. System Prompt (Appendix)

---

## Section A: Project Overview

### Q1. Type of AI System Developed
☑ Rule-based & Deterministic NLP (`WikiRetriever` 5-stage pipeline, `DateNormalizer`, `DatasetIngestor`)  
☑ Retrieval-based (Multi-source `SourceAggregator` across Wikipedia, Wikidata, Library of Congress, and OpenAlex)  
☐ Generative (LLM-based) (Optional legacy `FLAN-T5` in `requirements-ml.txt`, inactive in default runtime)  
☑ Hybrid (Combines multi-source archival retrieval, deterministic temporal reasoning, and corroboration scoring)  

**Explanation:** ChronoMind implements a deterministic multi-source historical corroboration engine. It combines `SourceAggregator` (concurrently querying Wikipedia, Wikidata, Library of Congress, and OpenAlex), a 5-stage `WikiRetriever` pipeline, context-anchored `DateNormalizer`, and a schema-agnostic `DatasetIngestor` with real-time NDJSON streaming. Optional ML dependencies (`FLAN-T5`, `SentenceTransformers`, `FAISS`, `Neo4j`) are isolated in `requirements-ml.txt` and inactive in the default runtime; see [metrics/ChronoMind_Metrics_Report.pdf](../metrics/ChronoMind_Metrics_Report.pdf) for verified runtime metrics.

### Q2. Platform Used for Deployment
☑ Web Application (TanStack Start + React 19 on Cloudflare Workers/D1 + Vite/React 18 SPA + FastAPI backend)  
☐ Mobile Application  
☐ Desktop Application  
☐ Messaging Platform  
☐ Cloud API only (no UI)  

**Explanation:** The production frontend (`custom frontend/app/`) runs on **Cloudflare Workers** (`https://web.chronomind.workers.dev`) with **Cloudflare D1** persistence, backed by a Python **FastAPI** service on Render (`https://chronomind-backend.onrender.com`). A standalone React 18 + Vite SPA also resides in `timeline_frontend/`.

### Q3. Deployment Link / Access Details

**Frontend Studio URL:** https://web.chronomind.workers.dev  
**Backend API URL:** https://chronomind-backend.onrender.com/api/v1/query  
**Metrics Report:** [metrics/REPORT.md](../metrics/REPORT.md) | [metrics/ChronoMind_Metrics_Report.pdf](../metrics/ChronoMind_Metrics_Report.pdf)

---

## Section B: Model & API Details

### Q4. Type of API Used
☐ OpenAI API  
☐ Google Gemini API  
☐ Azure OpenAI API  
☑ Custom REST API (Hosted FastAPI backend + Wikipedia API)  
☑ Local Model API (HuggingFace Transformers run locally/in-container)  

**Explanation:** ChronoMind relies on the MediaWiki REST API to dynamically fetch historical data based on user queries. Simultaneously, it serves its own intelligent endpoints using a FastAPI backend which runs local open-source HuggingFace models for NLP processing.

### Q5. Model Name Used
**Active Deterministic Engines & Optional ML Prototypes:** 
1. `SourceAggregator` + `WikiRetriever` (Active deterministic multi-source retrieval & 5-stage extraction)
2. `DatasetIngestor` + `DateNormalizer` (Active schema-agnostic DB/CSV/JSON ingestion & context-anchored ISO normalization)
3. `google/flan-t5-base` & `all-MiniLM-L6-v2` (Optional legacy prototypes in `requirements-ml.txt`, inactive in default runtime)

**Explanation:** The active runtime uses deterministic retrieval, regex/heuristic extraction, and multi-source corroboration with zero heavy ML model startup overhead. When `requirements-ml.txt` is installed, `/api/v1/extract` can optionally invoke `FLAN-T5` and `MiniLM` embeddings.

### Q6. Model Version
**Model Version:** Latest stable variants pulled from HuggingFace Hub.

**Explanation:** The HuggingFace `AutoModelForSeq2SeqLM` and `SentenceTransformer` libraries automatically download and cache the latest stable weights for the specified models.

---

## Section C: Context & Data Handling

### Q7. Contextual Memory Usage
☑ In-memory / Redis TTL Cache (FastAPI `InMemoryTTLCache` or optional Redis for query/dataset caching)  
☑ Persistent Studio Storage (Cloudflare D1 SQLite for saved timelines, projects, and user state)  
☐ Graph / Vector Store (FAISS & Neo4j are not active in the default runtime)  

**Explanation:** 
*   **Query & Dataset Caching:** Backend queries and uploaded datasets are cached with TTL eviction in `InMemoryTTLCache` (or Redis when `REDIS_URL` is configured).
*   **Studio Persistence:** Saved chronologies and projects in `custom frontend/app/` are persisted in Cloudflare D1 SQLite.

### Q8. Flow of Data in the System
**Data Flow Explanation:**
*   **Step 1:** User enters a historical query or uploads a `.csv`, `.tsv`, `.json`, or `.jsonl` dataset in `custom frontend/app/` (`https://web.chronomind.workers.dev`).
*   **Step 2:** For queries, the Cloudflare Worker calls `POST /api/v1/query` on FastAPI; for dataset uploads, it streams `POST /api/v1/dataset/stream` (`application/x-ndjson`) for real-time progress.
*   **Step 3:** `SourceAggregator` concurrently queries `Wikipedia`, `Wikidata`, `Library of Congress`, and `OpenAlex`, while `WikiRetriever` runs its 5-stage extraction pipeline.
*   **Step 4:** For uploaded databases, `DatasetIngestor` flattens arbitrary nested records, infers schema mappings dynamically, and passes sequential `anchor_year` values to `DateNormalizer`.
*   **Step 5:** `SourceAggregator` clusters duplicate events across providers, flags date conflicts (`conflict_flag`), and computes bounded `ConfidenceMetrics`.
*   **Step 6:** The structured `TimelineResponse` is cached in `InMemoryTTLCache` (or Redis) and persisted in Cloudflare D1 SQLite.
*   **Step 7:** The Studio UI renders the selected Format (`Timeline`, `Entities`, `Relationships`, `Evidence`) and Hook (`Trace`, `Compare`, `Causal chain`, `Verify`).

---

## Section D: Model Configuration & Behavior

### Q9. Model Parameters Used

| Parameter | Value | Justification |
| :--- | :--- | :--- |
| **Temperature (T5)** | `0.1` | Ensures highly deterministic, factual JSON extraction without hallucinations. |
| **Num Beams (T5)** | `3` | Uses beam search to find the most probable sequence during semantic extraction. |
| **Max Length (T5)** | `256` | Limits the extraction length to ensure concise historical facts. |
| **Top K (Bi-Encoder)** | `100` | Pulls a broad pool of candidates rapidly from FAISS. |
| **Top N (Cross-Encoder)**| `10` | Narrows down to the top 10 most relevant historical events for UI display. |

### Q10. Thinking Level & Role Assignment
**Thinking Level:**
☐ Basic (direct answers)  
☐ Intermediate (context-aware reasoning)  
☑ Advanced (multi-step reasoning) (Graph linking and Semantic RAG)  

**Role Assigned to System:**
☑ Domain Expert — Historical Intelligence Engine

**Thinking Level:** Advanced Reasoning — ChronoMind does not just fetch text; it utilizes Temporal Reasoning to map ambiguous periods ("Victorian Era") to exact dates, computes Relevancy Scores using four dimensions (Semantic Overlap, Action Presence, Causal Language, Entity Richness), and ranks them using multi-stage ML pipelines.

---

## Section E: Technology Stack

### Q11. Technology Stack Used
| Layer | Technology / Tool |
| :--- | :--- |
| **Production Frontend** | TanStack Start, React 19, TypeScript, Tailwind CSS, SVG Relationship Map (`custom frontend/app/`) |
| **Legacy / Alt Frontend** | React 18, Vite 8, Tailwind CSS, Framer Motion, Lucide React (`timeline_frontend/`) |
| **Backend** | Python, FastAPI, Uvicorn, Pydantic v2, `httpx`, `python-dateutil` |
| **Caching & Persistence** | `InMemoryTTLCache` (optional Redis) on backend; Cloudflare D1 SQLite on Workers |
| **Optional ML (`requirements-ml.txt`)** | HuggingFace Transformers (`FLAN-T5`), SentenceTransformers (`all-MiniLM-L6-v2`), FAISS, Neo4j (inactive by default) |
| **Cloud / Hosting** | Cloudflare Workers (`web.chronomind.workers.dev`) + Render (`chronomind-backend.onrender.com`) |

---

## Section F: Implementation Evidence (Code Snippets & Description)

### Q12. API Call Code Snippet
The following code from `App.jsx` shows how the frontend queries the ChronoMind backend:
```javascript
const fetchTimeline = async (e) => {
  e.preventDefault();
  if (!query.trim() || isLoading) return;
  
  setIsLoading(true);
  try {
    const response = await axios.post('https://chronomind-backend.onrender.com/api/v1/query', {
      query: query.trim()
    }, { timeout: 60000 });
    
    setEvents(response.data.events || []);
    setMeta({
      topic: response.data.topic,
      summary: response.data.summary,
      thumbnail: response.data.thumbnail
    });
  } catch (err) {
    setError('Could not fetch timeline. Please check your connection and try again.');
  }
};
```

### Q13. Domain Logic / Extraction Code Snippet
The Semantic Extraction using FLAN-T5 from `extractor.py`:
```python
def _extract_with_t5(self, text_chunk: str) -> List[Dict]:
    prompt = (
        "Extract the most significant historical event from the following text. "
        "Do not just copy a sentence. Summarize the core semantic action. "
        "Output strictly as JSON with keys: 'date', 'description', 'actor', 'location', 'significance_score' (1-10). "
        f"Text: {text_chunk}"
    )
    inputs = self.tokenizer(prompt, return_tensors="pt", max_length=512, truncation=True)
    outputs = self.model.generate(**inputs, max_length=256, temperature=0.1, num_beams=3)
    generated_text = self.tokenizer.decode(outputs[0], skip_special_tokens=True)
    
    try:
        cleaned_json = generated_text.strip("`").removeprefix("json").strip()
        event_dict = json.loads(cleaned_json)
        self._enrich_context(event_dict)
        return [event_dict]
    except json.JSONDecodeError:
        return self._extract_with_regex(text_chunk)
```

### Q14. Application Working Interface Description
The ChronoMind web interface consists of:
*   **Dynamic Backgrounds:** Ambient glowing orbs utilizing Tailwind blur classes that adapt to dark/light mode.
*   **Search Interface:** A premium, glassmorphism input bar with an animated search button and loading states (`framer-motion` loaders).
*   **Topic Summary Card:** Displays the Wikipedia extracted summary and thumbnail of the queried topic.
*   **Interactive Timeline Axis:** A vertical timeline layout. Events are marked with interactive dots that user can click to expand the `EventCard`.
*   **Animated Event Cards:** When triggered, cards gracefully animate into view, displaying the event date, headline, description, actors involved, and relevant Wikipedia images.

---

## Section G: GitHub Repository Link
**Repository URL:** [Insert GitHub Link]

The repository is structured into `timeline_frontend/` and `timeline_backend/`. Both folders include their respective dependencies (`package.json`, `requirements.txt`) and instructions for local execution.

---

## System Prompt (Appendix)
While ChronoMind is primarily an extraction engine and not a conversational chatbot, the FLAN-T5 zero-shot prompt acts as the system logic director:

```text
Extract the most significant historical event from the following text.
Do not just copy a sentence. Summarize the core semantic action.
Output strictly as JSON with keys: 
'date', 'description', 'actor', 'location', 'significance_score' (1-10).
Text: {text_chunk}
```

---

## Declaration
I confirm that the information provided above is accurate to the best of my knowledge.

**Student Signature:** Vishesh Jangir  
**Date:** 04.05.2026

---

## Addendum: Verified Production Architecture & Honest Metrics (Updated Nov 2026)

- **Active Backend (`timeline_backend/`):** Asynchronous FastAPI service orchestrating `SourceAggregator` across **4** providers (`Wikipedia`, `Wikidata`, `Library of Congress`, `OpenAlex`) with cross-source corroboration, date conflict detection, `DatasetIngestor` (`CSV`/`TSV`/`JSON`/`JSONL`), `InMemoryTTLCache` (optional Redis), and sliding-window `RateLimitMiddleware`.
- **Legacy `/api/v1/extract`:** Falls back to deterministic regex + 384-dim zero vectors when optional `requirements-ml.txt` packages (`transformers`, `torch`, `sentence-transformers`, `faiss`, `neo4j`, `spacy`) are not installed.
- **Frontends:** `timeline_frontend/` (React 18 + Vite 8 + Tailwind CSS) and `custom frontend/app/` (TanStack Start + React 19 + Cloudflare Workers + D1 `chronomind-db`).
- **Verified Benchmarks:** See [metrics/ChronoMind_Metrics_Report.pdf](file:///d:/projects/chronomind/metrics/ChronoMind_Metrics_Report.pdf) and [metrics/REPORT.md](file:///d:/projects/chronomind/metrics/REPORT.md) (`78/78` app tests + `15` proof tests passing, `75.0%` backend line coverage).
