from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class RunCommand:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str, command: str) -> Session:
        return await self._registry.run_command(session_id, command)
