from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class StopCommand:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str, run_id: str) -> Session:
        return await self._registry.stop_command(session_id, run_id)
