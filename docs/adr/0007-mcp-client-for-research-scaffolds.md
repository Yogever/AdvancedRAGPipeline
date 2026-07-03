# ADR 0007 — Research Scaffolds are created through an MCP client, not direct file writes

**Status:** Accepted

## Context

The Research Scaffold Continuation creates a folder of Research Notes inside the user's Obsidian vault. The codebase already has direct filesystem access to that vault — the Obsidian Adapter reads it as a plain folder — so the obvious implementation is ~10 lines of `pathlib` writing `.md` files.

Three approaches were considered:

1. **Direct filesystem write** — write the files straight into the vault path the Adapter already watches. Simplest by far; the end result inside Obsidian is identical.
2. **Spawn a stdio MCP server** — have the app launch an Obsidian MCP server as a child process per run. Self-contained lifecycle, but most such servers wrap Obsidian's Local REST API anyway, so Obsidian must still be running — and it adds a Node/uv runtime dependency.
3. **Connect to the already-running MCP endpoint** — the user runs Obsidian's Local REST API plugin, which exposes an MCP endpoint over HTTP on `127.0.0.1:27124` (bearer-token auth). The app becomes an MCP client via `langchain-mcp-adapters` and creates the folder/files through MCP tool calls.

## Decision

Approach 3: the ResearchAssistant is an **MCP client** connecting to the existing Obsidian Local REST API MCP endpoint, with the URL and token supplied via environment configuration.

## Reasons

- MCP client-side integration is an explicit learning objective of this project, and nothing in the codebase covers it yet. Direct file writes would produce the same vault contents while teaching nothing.
- Notes are created *through Obsidian itself*, which keeps Obsidian's own index, link graph, and plugins in the loop rather than racing them with external file writes.
- Reuses infrastructure the user already runs for other MCP clients — no new server process, no new runtime dependency beyond the Python client library.

## Consequences

- **Obsidian must be open** when the user picks the Research Scaffold Continuation. The failure must be caught and reported clearly ("Obsidian isn't running / Local REST API unreachable"), not surfaced as a raw connection traceback.
- Adds `langchain-mcp-adapters` as a dependency. Its API is async; the ResearchAssistant graph nodes are sync, so the scaffold node must bridge (e.g. `asyncio.run`) — an accepted local wart rather than a reason to convert the whole graph to async.
- The Local REST API's HTTPS port uses a self-signed certificate; the client must either trust it explicitly, disable verification for this localhost-only call, or use the plugin's plain-HTTP port.
- The bearer token is a secret and lives in `.env`, never in code or docs.
- The other two Continuations (Primer, Reading List) are unaffected — this decision is scoped to vault writes only.
