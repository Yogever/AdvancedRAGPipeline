# Advanced RAG Pipeline

A distributed, locally-run Retrieval-Augmented Generation (RAG) system that continuously ingests personal data (Obsidian notes, PDFs, markdown folders), embeds and indexes it into a vector store, and lets you query your own knowledge base in natural language from a CLI.

Built as a learning project and personal tool — deliberately microservice-based, without high-level data-layer frameworks like LlamaIndex, so every moving part (queueing, chunking, embedding orchestration, retrieval, agent loops) is explicit and owned.

---

## Project Goals

1. **Personal knowledge search** — ask natural language questions against your own notes, books, and code instead of grepping or re-reading.
2. **Learning by building** — hand-roll the pieces that frameworks usually hide: adapters, queues, embedding workers, RAG chains, agent loops, and LangGraph flows.
3. **Local-first and free** — everything runs on one machine; external services (Groq, Tavily, LangSmith) are free-tier.

### Constraints the design serves

- Very large file support (chunking + pagination)
- Continuous indexing — new and changed files are picked up automatically by live-watch daemons
- Multiple source types behind a common Adapter contract
- Accurate code and keyword search
- Resource-efficient enough for a single local machine

---

## Use Cases

- **Query mode** — "What do my notes say about CAP theorem?" Fixed RAG chain: retrieve top-k chunks, inject as context, answer with sources.
- **Agent mode** — multi-hop questions where the model decides when and what to search ("Compare what I wrote about Raft with my Paxos notes").
- **Research assistant** — "I want to learn more about distributed systems; what should I study next?" Summarizes what your notes already cover, finds the gaps, and suggests topics (with optional web search). Planned next: after picking a topic, continue with a CLI primer, a reading list, or auto-created research note scaffolds in Obsidian via MCP (see `docs/plans/research-continuations.md`).
- **Book ingestion** — drop PDFs in a folder, export them to markdown, and have them indexed alongside your notes.

---

## Basic Architecture

Independent microservices, decoupled by queues. Full domain vocabulary lives in [CONTEXT.md](CONTEXT.md); design decisions are recorded in [docs/adr/](docs/adr/).

```
                        INGESTION (write path)

 [Obsidian vault] --> [Obsidian Adapter]   (live-watch daemons:
 [.md folder]     --> [Markdown Adapter]    detect changes by content hash,
                            |               chunk per content type)
                            v
                      [Ingest Queue]        (Redis + Celery)
                            |
                            v
                    [Embedding Manager]     (tracks indexed state in MongoDB,
                            |                deletes stale vectors, dispatches jobs)
                            v
                       [Job Queue]          (Redis + Celery)
                            |
                            v
                   [Embedding Workers]      (embed via Ollama, write to Qdrant;
                            |                scale horizontally)
                            v
                     [Qdrant VectorStore]

                          QUERY (read path)

 [CLI] --> [RAG Service] --> retrieve from Qdrant --> answer via Groq LLM
       --> [Research Assistant] --> LangGraph graph: check knowledge ->
           suggest topics (Tavily web search) -> pause for user choice
           (checkpointed in MongoDB, survives restarts)
```

### Components

| Component | Location | Responsibility |
|---|---|---|
| **Adapters** | `src/adapters/` | Bridge a source system into the pipeline. Live-watch daemons that detect new/changed Documents by content hash, chunk them content-type-aware, and publish Chunks to the Ingest Queue. Obsidian vault + generic markdown folder; `science_books` is a standalone PDF→markdown exporter feeding the markdown adapter. |
| **Embedding Manager** | `src/embedding_manager/` | Orchestrates the pipeline: tracks which Documents are indexed (MongoDB), deletes stale vectors when a Document changes, dispatches EmbeddingJobs. Runs concurrency=1 so delete-before-dispatch is serialized. |
| **Embedding Workers** | `src/embedding_worker/` | Consume EmbeddingJobs, embed via Ollama (`nomic-embed-text`), write vectors to Qdrant. Write-only access; run several for throughput. |
| **RAG Service** | `src/rag/` | Query mode: fixed retrieve→inject→answer chain. Agent mode: hand-rolled tool-calling loop with a `search_notes` tool (multi-hop). Sessions and messages are logged to MongoDB. |
| **Research Assistant** | `src/research_assistant/` | LangGraph `StateGraph` (ADR 0006): knowledge summary from your notes → topic suggestions (optionally via Tavily) → `interrupt()` for the user's pick. Checkpointed to MongoDB; research sessions persisted. |
| **CLI** | `src/cli/` | Click-based entry point: `query`, `agent`, `research` commands. |
| **Shared** | `src/shared/` | Config (pydantic-settings), data models, MongoDB repositories, VectorStore wrapper, logging, LangSmith observability. |

### Key decisions (see `docs/adr/`)

- Chunking happens in the Adapter, not the Manager (0001)
- Redis + Celery as the queue layer (0002)
- Full re-index on document change, keyed by content hash (0003)
- Query mode is a fixed chain, not an agent (0004)
- Read/write split on the VectorStore abstraction (0005)
- LangGraph + MongoDB checkpointer for the Research Assistant (0006)
- Research note scaffolds will be created via an MCP client, not direct file writes (0007)

---

## Dependencies

### Infrastructure (via `docker-compose.yml`)

| Service | Purpose | Port |
|---|---|---|
| Redis 7 | Celery broker for the Ingest and Job Queues | 6379 |
| MongoDB 7 | Operations DB: document records, session logs, research sessions, LangGraph checkpoints | 27017 |
| Qdrant | Vector store | 6333 |
| Ollama | Local embedding model (`nomic-embed-text`, pulled automatically) | 11434 |
| RedisInsight | Optional queue inspection UI | 5540 |

### External services (free tier)

- **Groq** — LLM for answering, summarizing, and suggesting (`llama-3.1-8b-instant` by default). Requires `GROQ_API_KEY`.
- **Tavily** — web search tool for the Research Assistant. Requires `TAVILY_API_KEY`.
- **LangSmith** *(optional)* — tracing/observability. Enabled with `LANGSMITH_TRACING=true` + `LANGSMITH_API_KEY`.

### Python

Python 3.12. Main libraries (see `requirements.txt`): Celery, PyMongo, Redis, Pydantic + pydantic-settings, qdrant-client, LangChain (core / ollama / groq / qdrant / tavily / text-splitters), LangGraph + MongoDB checkpointer, Click, pymupdf4llm, LangSmith. Dev: pytest (`requirements-dev.txt`).

---

## Usage

### 1. Setup

```bash
python -m venv .venv
.venv/Scripts/activate        # Windows
pip install -r requirements-dev.txt
```

Create a `.env` in the repo root (all values have sensible localhost defaults except the secrets):

```ini
# Required
VAULT_HOST_PATH=C:/path/to/your/obsidian/vault   # host path, mounted read-only into the adapter
GROQ_API_KEY=...
TAVILY_API_KEY=...                                # research command only

# Optional overrides (defaults shown)
MONGODB_URI=mongodb://admin:secretpassword@localhost:27017/
MONGODB_DB_NAME=rag_pipeline
CELERY_BROKER_URL=redis://localhost:6379/0
GROQ_MODEL_ID=llama-3.1-8b-instant

# PDF export (science_books adapter)
SCIENCE_BOOKS_PATH=C:/path/to/pdfs
SCIENCE_BOOKS_OUTPUT_PATH=C:/path/to/markdown/output

# Optional LangSmith tracing
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=...
LANGSMITH_PROJECT=advanced-rag-pipeline
```

### 2. Start the pipeline (indexing side)

Compose services are grouped by profile:

```bash
# Everything needed to index: Redis, MongoDB, Qdrant, Ollama, manager, worker
docker compose --profile pipeline up -d

# Plus the containerized Obsidian adapter (watches your vault)
docker compose --profile adapters up -d
```

Adapters can also run directly on the host:

```bash
python -m adapters.obsidian          # live-watch your Obsidian vault
python -m adapters.markdown_folder   # live-watch a generic markdown folder
python -m adapters.science_books     # one-shot: export PDFs to markdown, then exit
```

New and changed files are chunked, embedded, and indexed automatically while the pipeline is up.

### 3. Query your data

Only the `cli` profile services (MongoDB, Qdrant, Ollama) need to be running:

```bash
docker compose --profile cli up -d

python -m cli query            # fixed-chain RAG: always retrieves top-k, then answers
python -m cli agent [--debug]  # agentic RAG: model decides when/what to search, multi-hop
python -m cli research         # suggests what to study next based on your notes' gaps
```

In `query`/`agent` REPLs: type questions, switch modes with `/query` and `/agent`, exit with `exit`. Answers include deduplicated source references. In `research`: name a topic, review what you already know vs. what's missing, then pick a suggestion (or ask a follow-up question first).

### 4. Tests

```bash
pytest
```

---

## Project Status

Working end to end: Obsidian + markdown ingestion, embedding pipeline, query/agent CLI, and the Research Assistant's topic-suggestion flow.

In progress (see `docs/plans/research-continuations.md`): Research Session **Continuations** — after picking a topic, choose a web-informed primer in the CLI, a reading list opened in the browser, or a research scaffold created in your Obsidian vault through MCP.
