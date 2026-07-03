# Plan — Research Session Continuations

Extend the ResearchAssistant so that after the user picks a Topic Suggestion, they choose a **Continuation**: a Primer in the CLI, a Reading List (with browser open), or a Research Scaffold created in the Obsidian vault via MCP. See CONTEXT.md for the terms; see ADR 0007 for the MCP decision.

## Decisions confirmed in the grilling session

1. **Continuations live inside the LangGraph graph** — new nodes after `human_choice`, second/third interrupts, consistent with ADR 0006. The Research Session records the whole run including the Continuation.
2. **Primer** = web-informed digest (LLM + Tavily tool loop, same pattern as `suggest_topics`), not RAG over the vault — the chosen topic is by construction a gap in the notes.
3. **Reading List** = Tavily results (title/URL/snippet) shown at an interrupt; the user picks one; the CLI opens it with `webbrowser` after the graph returns (side effect stays at the edge, not in a node).
4. **Research Scaffold via a real MCP client** connecting to the existing Obsidian Local REST API MCP endpoint (`https://127.0.0.1:27124/mcp/`, bearer token from `.env`) using `langchain-mcp-adapters`. See ADR 0007.

## Assumed (user was AFK — veto if wrong)

- **Research Note content = scaffold, not full content**: orientation paragraph, 3–5 guiding questions, curated links, `status: unread` / `source: research-assistant` frontmatter. Rationale: fully-written notes would be indexed by the live-watch Adapter and poison the Knowledge Summary — the assistant would count generated-but-unread text as "what you know".
- **Scaffold location**: `Research/<Chosen Title>/` at the vault root, folder name from the chosen suggestion title; configurable via config field.
- **Subtopic count**: LLM derives 3–5 Subtopics (config `num_subtopics`, default 4), one Research Note each, plus an index note (`<Topic>.md`) linking to them.
- **A fourth menu choice "just finish"** ends the session with no Continuation (recorded as such).
- **ResearchSession model grows** continuation fields rather than a new collection.

## Implementation steps

### 1. Graph (`src/research_assistant/graph.py`)

- Extend `ResearchState`: `continuation` (str), `primer` (str), `reading_list` (list[dict]), `picked_url` (str), `subtopics` (list[dict]), `created_notes` (list[str]).
- `human_choice`: on a valid pick, `goto="choose_continuation"` instead of `END`.
- New node `choose_continuation`: `interrupt()` with a payload offering `primer | reading_list | scaffold | done`; routes via `Command` to the matching node (or `END` for done). Invalid input re-prompts (same pattern as the existing pick).
- New node `generate_primer`: LLM with Tavily bound, bounded tool loop (reuse/extract the loop from `suggest_topics` into a helper), returns `{"primer": ...}` → `END`.
- New node `find_reading`: Tavily search on the chosen title, store top ~5 as `reading_list`, `interrupt()` for the pick, store `picked_url` → `END`.
- New node `create_scaffold`:
  1. LLM derives Subtopics from chosen title + `gaps` (strict TITLE/FOCUS text format, parsed like `_parse_suggestions`).
  2. One Tavily search per Subtopic (or one batched search) for curated links.
  3. Compose each Research Note's markdown (frontmatter + orientation + questions + links) — composition is pure/testable, separate from I/O.
  4. Write folder + files through the MCP client; store `created_notes` → `END`.

### 2. MCP client wrapper (`src/research_assistant/obsidian_notes.py`)

- Thin wrapper around `langchain-mcp-adapters` `MultiServerMCPClient` (streamable HTTP transport, auth header, self-signed-cert handling — or the plugin's plain-HTTP port 27123 if enabled).
- Exposes a sync `create_notes(folder, files: dict[str, str]) -> list[str]` that bridges async internally (`asyncio.run`).
- Connection failure raises a domain error the CLI renders as "Obsidian isn't running / Local REST API unreachable."

### 3. Config (`src/research_assistant/config.py`, `.env`)

- `obsidian_mcp_url`, `obsidian_api_key` (secret), `scaffold_root` (default `Research`), `num_subtopics` (default 4), `reading_list_size` (default 5).

### 4. Persistence (`src/shared/models/research_session.py`)

- Add `continuation: str`, `primer: str | None`, `picked_url: str | None`, `created_notes: list[str]`. Repository is schema-less Mongo — no migration needed. `service._finalize` copies them from the final state.

### 5. CLI (`src/cli/__main__.py` `research` command)

- The existing `while "__interrupt__"` loop gains rendering for the two new interrupt payload shapes (continuation menu; reading list). Payloads carry a `kind` field so the CLI switches on payload type instead of key-sniffing.
- After completion: print the primer, or `webbrowser.open(picked_url)`, or list created note paths.

### 6. Tests

- Unit: subtopic parsing, Research Note composition (pure function), continuation routing with a scripted fake LLM/checkpointer (follow existing test patterns in `tests/`).
- Manual verify: full run of each Continuation, including the Obsidian-closed error path.

## Known risks / open threads

- **Feedback loop**: scaffold notes *will* be indexed by the Obsidian Adapter. Accepted for now because scaffolds are thin and frontmatter-marked; a future refinement could make `check_knowledge` (or the Adapter) discount `status: unread` notes.
- **gpt-oss/Groq format drift**: new strict-format prompts need the same defensive parsing as existing ones (`_clean_field` exists for a reason).
- **Async bridge**: `asyncio.run` inside a sync graph node fails if an event loop is already running — fine for the Click CLI, revisit if the graph is ever served async.
