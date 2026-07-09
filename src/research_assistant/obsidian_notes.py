import asyncio

import httpx
from langchain_mcp_adapters.client import MultiServerMCPClient

_VAULT_WRITE_TOOL = "vault_write"


class ObsidianUnreachableError(RuntimeError):
    """The Obsidian Local REST API MCP endpoint could not be reached —
    Obsidian is probably closed or the Local REST API plugin is disabled."""


def _insecure_httpx_client(headers=None, timeout=None, auth=None) -> httpx.AsyncClient:
    """The Local REST API serves HTTPS with a self-signed certificate.
    The endpoint is localhost-only, so skipping verification is acceptable."""
    return httpx.AsyncClient(
        verify=False,
        follow_redirects=True,
        headers=headers,
        timeout=timeout if timeout is not None else httpx.Timeout(30.0),
        auth=auth,
    )


class ObsidianNotesClient:
    """Sync facade over the async MCP client so graph nodes can call it directly.

    Connects to the Obsidian Local REST API MCP endpoint (ADR 0007) and creates
    Research Notes via the server's vault_write tool.
    """

    def __init__(self, url: str, api_key: str):
        self._client = MultiServerMCPClient(
            {
                "obsidian": {
                    "transport": "streamable_http",
                    "url": url,
                    "headers": {"Authorization": f"Bearer {api_key}"},
                    "httpx_client_factory": _insecure_httpx_client,
                }
            }
        )

    def create_notes(self, files: dict[str, str]) -> list[str]:
        """Write each vault-relative path → markdown content pair.
        Parent folders are created by the server. Returns the written paths."""
        return asyncio.run(self._create_notes(files))

    async def _create_notes(self, files: dict[str, str]) -> list[str]:
        try:
            tools = await self._client.get_tools(server_name="obsidian")
        except Exception as exc:
            raise ObsidianUnreachableError(
                "Could not reach the Obsidian MCP endpoint. Make sure Obsidian "
                "is running and the Local REST API plugin is enabled."
            ) from exc

        by_name = {tool.name: tool for tool in tools}
        if _VAULT_WRITE_TOOL not in by_name:
            raise RuntimeError(
                f"Obsidian MCP server does not expose a '{_VAULT_WRITE_TOOL}' tool "
                f"(found: {sorted(by_name)})."
            )

        write = by_name[_VAULT_WRITE_TOOL]
        created = []
        for path, content in files.items():
            await write.ainvoke({"path": path, "content": content})
            created.append(path)
        return created
