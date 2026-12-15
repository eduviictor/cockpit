from cockpit.app.registry import SessionRegistry
from cockpit.core.models import McpServer


class ListMcpServers:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str) -> list[McpServer]:
        return await self._registry.mcp_servers(session_id)
