from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Effort, Session


class ChangeEffort:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str, effort: Effort | None) -> Session:
        return await self._registry.change_effort(session_id, effort)
