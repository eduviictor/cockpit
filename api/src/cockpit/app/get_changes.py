from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Changes
from cockpit.core.ports import Workspace


class GetChanges:
    def __init__(self, registry: SessionRegistry, workspace: Workspace) -> None:
        self._registry = registry
        self._workspace = workspace

    async def __call__(self, session_id: str) -> Changes:
        return await self._workspace.changes(self._registry.get(session_id).cwd)
