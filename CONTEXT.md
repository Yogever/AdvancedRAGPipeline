# Domain Glossary

## Document
A source artifact as it exists in the source system — one Obsidian `.md` note, one `.pdf` file, one source code file. A Document is what an Adapter reads; it is never sent over the queue.

## Chunk
A content-type-aware fragment produced by an Adapter from a Document, sized appropriately for embedding. A Chunk is the unit that travels over the queue. A Chunk always belongs to exactly one Document.

## Chunking
The process of splitting a Document into Chunks. Chunking is performed by the Adapter — not the Manager — because the Adapter has knowledge of the content type and can apply the appropriate strategy (e.g. split by heading for Markdown, by page for PDF, by function for code).

## Embedding
The vector representation of a Chunk, produced by calling an embedding model. The artifact stored in the Vector DB. "Embed" (verb) = the act of producing an Embedding from a Chunk.

## Indexing
The act of storing an Embedding in the Vector DB. Distinct from embedding: an EmbeddingWorker first *embeds* a Chunk (produces the vector), then *indexes* it (writes it to the Vector DB).

## VectorStore
The component that stores Embeddings and supports similarity search over them. Backed by Qdrant in the current implementation. Named independently from Qdrant so the domain term stays stable if the implementation changes again.

## OperationsDB
The MongoDB instance used for pipeline and application state that isn't job-queue-level tracking (which belongs to Celery/Redis). Stores: which Documents have been indexed, pagination state for large Documents mid-processing, Session logs, LangGraph checkpoints, and Research Sessions. Originally internal-only; now also backs user-facing state like Research Sessions.

## Ingest Queue
The queue that carries raw Chunks from Adapters to the EmbeddingManager. Adapters publish one message per Chunk; the EmbeddingManager subscribes and consumes them. Implemented on the same Redis/Celery infrastructure as the Job Queue — Adapters call `send_task("embedding_manager.tasks.ingest_chunk", ...)` without importing EmbeddingManager code directly.

## Job Queue
The queue that carries EmbeddingJobs from the EmbeddingManager to EmbeddingWorkers. Each EmbeddingJob is consumed by exactly one EmbeddingWorker (point-to-point, not pub/sub). Implemented with Redis as the broker and Celery as the task queue layer. Not called a "Message Bus" — there is no fanout or publish/subscribe pattern here.

## EmbeddingJob
The queue message dispatched by the EmbeddingManager and consumed by an EmbeddingWorker. Wraps a Chunk with job-level metadata: job ID, source Document reference, retry count, priority, and any other orchestration data. A Chunk is the content; an EmbeddingJob is the envelope that carries it through the pipeline.

## EmbeddingManager
The microservice that orchestrates the embedding pipeline. Responsible for tracking which Documents have been processed, dispatching Chunks as EmbeddingJobs to the Job Queue, and managing VectorStore state. Holds read and delete access to the VectorStore: when the first Chunk of a changed Document arrives, the EmbeddingManager queries the VectorStore for existing records and deletes them before dispatching any EmbeddingJobs. Runs with Celery concurrency=1 so delete-before-dispatch is serialised without locks. Does not embed anything itself — that is the EmbeddingWorker's job.

## EmbeddingWorker
The microservice that consumes EmbeddingJobs from the Job Queue and embeds them by calling the embedding model, then writes the resulting Embedding into the VectorStore. Holds write-only access to the VectorStore — it never reads or deletes. Multiple EmbeddingWorker instances can run in parallel to scale throughput. Named for its primary and most expensive responsibility: calling the embedding model.

## Query
A natural language question submitted by the user via the CLI. The input to the RAGService.

## Response
The natural language answer returned by the RAGService after retrieval and LLM generation. The output the CLI displays to the user.

## RAGService
The microservice that handles user queries end to end. Receives a natural language Query from the CLI, retrieves relevant Chunks from the Vector DB, injects them as context into a prompt, calls the LLM via the LLM Wrapper, and returns a natural language Response. Uses a Reranker post-MVP.

## Session
A single CLI process run, from launch to exit. Identified by a `session_id` generated once at startup and persisted as one growing document in the OperationsDB. A Session contains an ordered sequence of Messages and tracks `started_at`/`ended_at` and a running message count. Switching between Query and Agent mode mid-run (`/query`, `/agent`) does not start a new Session — it only changes the mode recorded on subsequent Messages.

## Message
One user turn within a Session: a single Query submitted through the CLI, together with the mode it was answered in (Query or Agent), its Response, any Sources returned, the Tool Calls made to produce it (Agent mode only), and an Error if the turn failed. Numbered sequentially within its Session (`message_number`). Where Query/Response describe the request/reply pair in isolation, a Message is the persisted record of that pair plus everything that happened to produce it.

## Tool Call
One invocation of a tool (e.g. `search_notes`) made by the LLM during an Agent-mode Message's reasoning loop. Recorded with its iteration number, exact parameters, the retrieved content and Sources it returned, and an Error if the invocation failed. A single Message may have zero Tool Calls (Query mode, or an Agent turn answered without searching) or several (multi-hop retrieval).

## EmbeddingClient
A component that abstracts communication with an embedding model — receiving text and returning a vector. Backed by LangChain's `Embeddings` interface in the current implementation. The EmbeddingWorker calls the EmbeddingClient without knowing which model or provider is underneath. Named independently from LangChain so the domain term remains stable if the implementation changes.

## LLMClient
A component that abstracts communication with a language model — sending a prompt and receiving a response. Backed by LangChain in the current implementation. The RAGService calls the LLMClient without knowing which LLM or framework is underneath. Named independently from LangChain so the domain term remains stable if the implementation changes.

## Reranker
_(Post-MVP)_ A sub-component of the RAGService. Takes the initial set of Chunks returned by the vector search and re-orders them by relevance before context injection. Not a separate microservice — lives inside the RAGService. Implementation is swappable (cross-encoder model, LLM-based, etc.).

## Adapter
A service that bridges a specific source system (Obsidian vault, local folder, etc.) into the pipeline. An Adapter watches its source for new or changed Documents, performs Chunking, and puts the resulting Chunks onto the Queue. Runs as a live-watch daemon. Uses content hashing to detect Document changes — not file modification timestamps, which are unreliable under sync tools and editors.

## Source ID
An opaque, stable, unique string that an Adapter assigns to a Document. No system-wide format is prescribed — each Adapter uses whatever constitutes a stable identity in its source system (file path, message ID, thread ID, URL, etc.). Used as the deletion key when re-indexing a changed Document. Must be unique within a source type and stable across Document versions. Human-readable location info belongs in the Chunk's `metadata`, not here.

## Content Hash
A hash of a Document's raw content, stored in the OperationsDB alongside the `source_id`. The Adapter compares the current hash against the stored hash to decide whether a Document needs re-indexing. A changed hash triggers a full re-index of the Document.

## Topic
A subject the user names when asking the ResearchAssistant for help — e.g. "distributed systems". The input to a Research Session. Distinct from a Query: a Topic is a broad subject to explore, not a question with a direct answer.

## Knowledge Summary
An LLM-generated digest of what the user's existing notes cover about a Topic, produced by similarity-searching the VectorStore for the Topic and summarizing the retrieved Chunks. Used to steer Topic Suggestions away from what the user already knows.

## Topic Suggestion
One LLM-proposed related topic — a short title plus a one-line rationale — offered to the user as a possible next thing to research. The ResearchAssistant proposes several per Research Session; the user picks exactly one.

## Research Session
One run of the ResearchAssistant: a Topic, its Knowledge Summary, the Topic Suggestions generated, the one the user picked, and the Continuation that followed. Persisted as one document in the OperationsDB's `research_sessions` collection. Distinct from a (RAG CLI) Session, which tracks Query/Agent-mode Messages, not topic research.

## ResearchAssistant
The LangGraph-based component that runs a Research Session: checks the Knowledge Summary, proposes Topic Suggestions (optionally consulting web search), pauses for the user to pick one, then carries out the user's chosen Continuation. The first production use of LangGraph in this codebase — RAGService's agent mode instead uses a hand-rolled tool-calling loop.

## Continuation
The follow-up action the user picks after choosing a Topic Suggestion, closing out a Research Session. Exactly one of: Primer, Reading List, or Research Scaffold.

## Primer
A web-informed digest of the chosen topic, displayed in the CLI. The mirror image of a Knowledge Summary: the Knowledge Summary describes what the user's notes already cover; a Primer introduces what they don't.

## Reading List
A ranked set of web pages (title, URL, snippet) found for the chosen topic. The user picks one and is taken to it — the "directed to a web page" Continuation.

## Research Scaffold
A folder of Research Notes created in the user's Obsidian vault for the chosen topic — the workspace the user studies in. A workbook, not an encyclopedia: it is deliberately thin so the vault keeps reflecting what the user actually knows.

## Research Note
One generated file within a Research Scaffold, covering a single Subtopic: a short orientation paragraph, guiding questions to answer while studying, and curated links. Marked with frontmatter identifying it as generated and unread, so untouched Research Notes are distinguishable from notes the user wrote.

## Subtopic
One facet of a chosen topic, derived by the LLM when building a Research Scaffold. Each Subtopic maps to exactly one Research Note.
