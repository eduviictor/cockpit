from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class BackgroundCommand:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str) -> Session:
        return await self._registry.background(session_id)
