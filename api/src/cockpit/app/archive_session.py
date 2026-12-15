from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class ArchiveSession:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str, archived: bool) -> Session:
        return await self._registry.archive(session_id, archived)
