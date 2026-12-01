> **Implementation Status Note:** This document describes the verified ChronoMind architecture and evaluation. For live machine-generated benchmarks and test evidence, see [metrics/REPORT.md](../metrics/REPORT.md) and [metrics/ChronoMind_Metrics_Report.pdf](../metrics/ChronoMind_Metrics_Report.pdf).

# ChronoMind: A Multi-Source Deterministic Architecture for Historical Timeline Extraction & Corroboration

**Abstract**  
The extraction and chronological ordering of historical events from unstructured text and heterogeneous archival datasets remains a complex challenge in Information Extraction. Purely generative Large Language Models (LLMs) introduce computational overhead and chronological hallucinations, whereas single-source extractors miss cross-archive corroboration. ChronoMind implements a deterministic multi-source retrieval and corroboration architecture (`SourceAggregator` across Wikipedia, Wikidata, Library of Congress, and OpenAlex) paired with a 5-stage `WikiRetriever` extraction pipeline, a schema-agnostic `DatasetIngestor` (CSV/TSV/JSON/JSONL), and context-anchored ISO 8601 date normalization (`DateNormalizer`). Optional sequence-to-sequence (`FLAN-T5`) and embedding (`all-MiniLM-L6-v2`) prototypes remain available via `requirements-ml.txt` for `/api/v1/extract`. By decoupling retrieval, temporal normalization, cross-source corroboration, and confidence scoring, ChronoMind delivers verifiable, hallucination-resistant historical timelines at sub-second local latency.

## 1. Introduction
Historical documents, archival records, and encyclopedia entries contain rich but unstructured narratives. Researchers, students, and analysts increasingly require computational tools capable of extracting these sparse occurrences and arranging them into structured, interactive timelines. Natural Language Processing has made immense strides in Information Extraction (IE) tasks, however, adapting IE specifically for deep chronological aggregation presents unique challenges: temporal ambiguity (e.g., "three years later"), discontinuous multi-actor events, and dense semantic dependencies.

Recent trends favor utilizing Large Language Models (LLMs) for complex extraction. While effective, applying generative models to historical data often leads to temporal hallucinations and unacceptably high inference costs when parsing comprehensive textbooks. ChronoMind mitigates these issues by proposing a hybrid methodological pipeline. 

The primary novelty of ChronoMind lies in its decoupled, cascaded approach: it anchors dates using deterministic algorithms to prevent hallucination, utilizes lightweight masked language models optimized specifically for token classification, and relegates generative models strictly to the final summarization layer. 

## 2. Literature Review
The domain of temporal extraction is historically rooted in the TimeML specification and datasets like TempEval and WikiWars. Early systems, such as SUTime and HeidelTime, utilize robust, language-specific regular expressions to capture and normalize temporal expressions effectively. 

Conversely, event and relation extraction heavily relied on the ACE-2005 corpus, with early architectures using Support Vector Machines and Conditional Random Fields. The introduction of Bidirectional Encoder Representations from Transformers (BERT) shifted the paradigm toward token classification.

Contemporary tools attempt to subsume these discrete sub-tasks (Coreference Resolution, TimeX, Relation linking) into a single Generative Pre-trained Transformer prompt. While commercial LLMs demonstrate high qualitative competency, quantitative evaluations reveal significant hallucination in strict temporal mapping. ChronoMind differentiates itself from existing literature by specifically orchestrating Span-based BERT architectures (e.g., SpanBERT) in parallel with deterministic TimeX models, effectively fusing the reliability of heuristics with the semantic power of deep learning.

## 3. Methodology
ChronoMind operates as a deterministic multi-stage pipeline with optional ML extensions:

**A. Multi-Source Retrieval & 5-Stage Extraction**  
For topic queries (`/api/v1/query`), `SourceAggregator` concurrently queries four archival providers (`Wikipedia`, `Wikidata`, `Library of Congress`, and `OpenAlex`) with fault-tolerant `asyncio.gather` orchestration. Wikipedia extracts pass through `WikiRetriever` (`_stage_clean` -> `_stage_extract` -> `_stage_score` -> `_stage_validate` -> `_stage_enrich`). For uploaded databases (`/api/v1/dataset` and `/api/v1/dataset/stream`), `DatasetIngestor` flattens arbitrary CSV/TSV/JSON/JSONL records, infers schema mappings dynamically, and streams real-time NDJSON progress.

**B. Temporal Expression Normalization (`DateNormalizer` & `TemporalReasoner`)**  
Absolute markers (ISO 8601, `Month DD, YYYY`, BCE/CE), century spans (`early 19th century`), and historical epochs (`Mughal era`, `French Revolution`) are normalized into sortable ISO-like keys (`-0044-03-15` for 44 BCE). Relative expressions (e.g., `"three years later"`, `"the following spring"`) are resolved deterministically when a sequential `anchor_year` is present.

**C. Cross-Source Corroboration & Confidence Scoring**  
`SourceAggregator` clusters events across providers using year tolerance (`±1`) and title similarity (`>= 0.65` or token overlap `>= 0.50`), flags date conflicts (`conflict_flag`), and computes a bounded `ConfidenceMetrics` score (`0.40 * model_probability + 0.40 * source_agreement + 0.20 * temporal_consistency`, penalized on conflict).

## 4. System Architecture
ChronoMind's production architecture is built for low-latency serverless and container deployment:

*   **Backend API:** Asynchronous Python FastAPI (`timeline_backend/`) with Pydantic v2 validation, sliding-window IP rate limiting (`RateLimitMiddleware`), `InMemoryTTLCache` (with optional Redis), and NDJSON streaming for large dataset ingestion.
*   **Optional ML Prototypes:** `requirements-ml.txt` provides optional `FLAN-T5` (`TimelineExtractor`) and `all-MiniLM-L6-v2` (`ModelStore` / `TemporalReasoner`) support for legacy `/api/v1/extract`; in default runtime without heavy ML dependencies, `/api/v1/extract` runs a deterministic regex fallback.
*   **Production Studio UI:** `custom frontend/app/` runs **TanStack Start + React 19** deployed on **Cloudflare Workers** (`https://web.chronomind.workers.dev`) with **Cloudflare D1** SQLite persistence (3 migrations) and an interactive SVG Relationship Map (`Timeline`, `Entities`, `Relationships`, `Evidence` formats and `Trace`, `Compare`, `Causal chain`, `Verify` hooks). A secondary Vite/React 18 SPA also exists in `timeline_frontend/`.

## 5. Results & Evaluation
All quantitative figures below are measured directly in [metrics/REPORT.md](../metrics/REPORT.md):

*   **Date Normalization & Relative Anchoring:** `DateNormalizer` achieves **100.0%** exact match on parseable absolute/BCE/century/epoch fixtures and **100.0%** deterministic resolution on context-anchored relative expressions (with `anchor_year`), while returning `Unknown` (`0.0%`) when no anchor context is provided.
*   **Multi-Source Corroboration:** Across test fixtures, `SourceAggregator` merges multi-provider candidates, detects date conflicts (`conflict_flag`), and preserves provider availability under simulated upstream errors.
*   **Throughput & Document Latency:** Deterministic `DatasetIngestor` processes **1,000 CSV rows** in under **0.05 s**, and `WikiRetriever` / `MasterPipeline` process **~5,000-word historical documents** in sub-second wall-clock time on local CPUs (see `document_5000_word_benchmark` in [metrics/metrics_snapshot.json](../metrics/metrics_snapshot.json)).

## 6. Conclusion
The ChronoMind project demonstrates that while large language models present highly capable reasoning engines, specific data challenges such as historical timeline generation require rigid, verifiable extraction. By orchestrating a cascaded NLP pipeline combining sequence classification and deterministic date anchoring, ChronoMind achieves a scalable, hallucination-resistant architecture capable of mapping human history accurately and inexpensively.

## 7. Future Work
Future iterations of ChronoMind will address conflicting historiography. When analyzing sources that contradict each other regarding specific dates, a multi-source reconciliation module (utilizing cross-document coreference resolution) will be introduced to prompt human-in-the-loop verification, further solidifying the pipeline's credibility in professional academic contexts.
