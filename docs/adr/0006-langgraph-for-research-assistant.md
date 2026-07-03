# ADR 0006 — LangGraph with a MongoDB checkpointer for ResearchAssistant

**Status:** Accepted

## Context

The ResearchAssistant needs to: check a Knowledge Summary derived from the VectorStore, propose Topic Suggestions (optionally consulting web search), then pause and wait for the user to pick one — potentially across a restart of the CLI process. RAGService's existing agent mode (ADR 0004 addendum) handles multi-step tool use with a hand-rolled `bind_tools` + while-loop, with no pause/resume concept.

Two approaches were considered:

1. **Match the existing pattern** — a hand-rolled tool loop inside a `ResearchAssistantService`, with the CLI prompting for the topic pick inline (no formal pause/resume).
2. **LangGraph `StateGraph`** — model the flow as explicit nodes (`check_knowledge` → `suggest_topics` → `human_choice`), using `interrupt()` to pause at the pick step and a `MongoDBSaver` checkpointer so that pause survives a process restart.

## Decision

Use a **LangGraph `StateGraph`**, checkpointed to MongoDB via `langgraph-checkpoint-mongodb` (new dependency), with `thread_id` set to the CLI session ID.

## Reasons

- This flow has a genuine pause built into its shape — the graph cannot proceed past the topic pick without external input — which is exactly what `interrupt()`/`Command(resume=...)` model, and not something the existing while-loop pattern expresses.
- A MongoDB-backed checkpointer means a paused Research Session survives a CLI crash or restart; an `InMemorySaver` would lose it.
- This establishes LangGraph as the pattern for future agents that need explicit multi-step control flow or human-in-the-loop pauses, without retrofitting RAGService, which has no such requirement.

## Consequences

- This codebase now has two different agent-orchestration patterns side by side: RAGService's hand-rolled tool loop (no pause/resume, no checkpointer) and ResearchAssistant's LangGraph StateGraph (checkpointed, interruptible). This is deliberate, not drift — pick whichever pattern matches whether the agent needs a pause/resume point, not by default.
- Adds `langgraph-checkpoint-mongodb` as a new dependency.
- `research_sessions` reads/writes share the OperationsDB MongoDB instance with LangGraph's own checkpoint collections; they are separate collections, not the same schema.
